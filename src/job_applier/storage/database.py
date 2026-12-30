import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from job_applier.storage.database_backups import DatabaseBackups, DatabaseUpdateError


class Database:
    """Banco SQLite local (data/job_applier.db): fonte da verdade das vagas, perguntas e execuções.

    O esquema evolui por migrações numeradas (PRAGMA user_version), aplicadas na primeira conexão;
    cada bloco `with database.connect()` é uma transação.

    A atualização de um banco que já existe reserva a escrita, salva uma cópia (DatabaseBackups) e aplica tudo numa
    transação só: ou o banco chega à última versão, ou fica como estava. Outro processo que abra o banco nesse
    momento espera a reserva e já o encontra atualizado.
    """

    _UPDATE_WAIT_SECONDS = 60.0

    _MIGRATIONS = (
        # 1: vagas e perguntas desconhecidas
        """
        CREATE TABLE IF NOT EXISTS job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_key TEXT NOT NULL UNIQUE,
            company TEXT NOT NULL,
            title TEXT NOT NULL,
            location TEXT,
            url TEXT,
            locale TEXT NOT NULL,
            focus TEXT NOT NULL,
            is_support_role INTEGER NOT NULL,
            fit_percentage INTEGER NOT NULL,
            matched_terms TEXT NOT NULL,
            missing_terms TEXT NOT NULL,
            resume_path TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS unknown_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_key TEXT NOT NULL UNIQUE,
            question TEXT NOT NULL,
            occurrences INTEGER NOT NULL,
            last_application_id INTEGER REFERENCES job_applications(id),
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        );
        """,
        # 2: dados do anúncio do LinkedIn, CV opcional (vagas ignoradas) e registro das execuções
        """
        CREATE TABLE job_applications_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_key TEXT NOT NULL UNIQUE,
            company TEXT NOT NULL,
            title TEXT NOT NULL,
            location TEXT,
            url TEXT,
            description TEXT,
            locale TEXT NOT NULL,
            focus TEXT NOT NULL,
            is_support_role INTEGER NOT NULL,
            fit_percentage INTEGER NOT NULL,
            matched_terms TEXT NOT NULL,
            missing_terms TEXT NOT NULL,
            resume_path TEXT,
            apply_type TEXT,
            applicants INTEGER,
            posted_on TEXT,
            status TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO job_applications_new (
            id, job_key, company, title, location, url, locale, focus, is_support_role, fit_percentage,
            matched_terms, missing_terms, resume_path, status, created_at, updated_at
        )
        SELECT
            id, job_key, company, title, location, url, locale, focus, is_support_role, fit_percentage,
            matched_terms, missing_terms, resume_path, status, created_at, updated_at
        FROM job_applications;
        DROP TABLE job_applications;
        ALTER TABLE job_applications_new RENAME TO job_applications;

        CREATE TABLE scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            reason TEXT,
            jobs_seen INTEGER NOT NULL,
            jobs_recorded INTEGER NOT NULL
        );
        """,
        # 3: link das vagas externas; as já registradas (nunca reabertas) também ficam pendentes
        """
        ALTER TABLE job_applications ADD COLUMN external_apply_url TEXT;
        UPDATE job_applications SET status = 'pendente_aplicar_manualmente'
        WHERE apply_type = 'site_externo' AND status = 'cv_gerado';
        """,
        # 4: quando a candidatura foi enviada (o limite diário de envios conta por esta data)
        """
        ALTER TABLE job_applications ADD COLUMN applied_at TEXT;
        """,
        # 5: quando cada busca foi percorrida inteira (a próxima pede só o que foi publicado depois)
        """
        CREATE TABLE search_progress (
            search_key TEXT PRIMARY KEY,
            completed_at TEXT NOT NULL
        );
        """,
        # 6: "vaga de suporte" virou "vaga de área recusada", configurável por pessoa no glossário
        """
        ALTER TABLE job_applications RENAME COLUMN is_support_role TO is_unwanted_role;
        """,
        # 7: tipo do campo e opções da pergunta desconhecida (a interface mostra as opções para escolher)
        """
        ALTER TABLE unknown_questions ADD COLUMN field_kind TEXT;
        ALTER TABLE unknown_questions ADD COLUMN options TEXT NOT NULL DEFAULT '[]';
        """,
        # 8: erros que podem ter sido um envio (o clique em enviar foi tentado) saem da fila de novas tentativas
        """
        UPDATE job_applications SET status = 'envio_iniciado'
        WHERE status = 'erro' AND (
            notes LIKE 'Cliquei em enviar, mas o LinkedIn não mostrou a confirmação%'
            OR notes LIKE 'Não consegui clicar em ''Enviar candidatura''%'
            OR notes LIKE 'Não consegui clicar em ''Submit application''%'
        );
        """,
        # 9: vagas cuja página não pôde ser lida (em dias diferentes) deixam de segurar a busca
        """
        CREATE TABLE unreadable_jobs (
            linkedin_id TEXT PRIMARY KEY,
            failed_days INTEGER NOT NULL,
            last_failed_on TEXT NOT NULL
        );
        """,
        # 10: vagas sem botão de candidatura reconhecido não entravam em fila nenhuma nem no resumo do dia
        """
        UPDATE job_applications SET
            status = 'pendente_aplicar_manualmente',
            notes = COALESCE(notes, 'Não reconheci o botão de candidatura: confira no LinkedIn se dá para se '
                || 'candidatar ou se você já se candidatou. O robô não tenta esta vaga.')
        WHERE apply_type = 'desconhecido' AND status = 'cv_gerado';
        """,
        # 11: marcações feitas no painel. É outra tabela porque a v0.1.0 recusa colunas que não conhece nas vagas
        """
        CREATE TABLE job_markings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL REFERENCES job_applications(id),
            action TEXT NOT NULL,
            status TEXT NOT NULL,
            marked_at TEXT NOT NULL,
            previous_status TEXT NOT NULL,
            previous_notes TEXT,
            previous_updated_at TEXT NOT NULL,
            previous_applied_at TEXT
        );
        CREATE INDEX job_markings_by_application ON job_markings (application_id);
        """,
        # 12: retornos das empresas, um por linha, para guardar o histórico; outra tabela pelo mesmo motivo da 11
        """
        CREATE TABLE company_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL REFERENCES job_applications(id),
            stage TEXT NOT NULL,
            responded_on TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX company_responses_by_application ON company_responses (application_id);
        """,
        # 13: buscas que encontraram cada vaga e vagas puladas na lista, só para as estatísticas
        """
        CREATE TABLE job_searches (
            linkedin_id TEXT NOT NULL,
            search TEXT NOT NULL,
            found_at TEXT NOT NULL,
            PRIMARY KEY (linkedin_id, search)
        );
        CREATE TABLE skipped_cards (
            linkedin_id TEXT PRIMARY KEY,
            reason TEXT NOT NULL,
            skipped_at TEXT NOT NULL
        );
        """,
        # 14: perguntas da última tentativa de cada vaga pendente; unknown_questions só guarda a última vaga de cada uma
        """
        CREATE TABLE blocking_questions (
            application_id INTEGER NOT NULL REFERENCES job_applications(id),
            position INTEGER NOT NULL,
            question TEXT NOT NULL,
            field_kind TEXT NOT NULL,
            options TEXT NOT NULL,
            max_length INTEGER,
            seen_at TEXT NOT NULL,
            PRIMARY KEY (application_id, position)
        );
        """,
    )

    def __init__(self, path: Path, backups: DatabaseBackups | None = None) -> None:
        self._path = path
        self._backups = backups or DatabaseBackups(path)
        self._schema_ready = False

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._schema_ready:
            self._update_schema()
            self._schema_ready = True
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _update_schema(self) -> None:
        """Com autocommit=True, o executescript não encerra por conta própria a transação aberta em _migrate."""
        with closing(sqlite3.connect(self._path, timeout=self._UPDATE_WAIT_SECONDS, autocommit=True)) as connection:
            if self._version(connection) < len(self._MIGRATIONS):
                self._migrate(connection)

    def _migrate(self, connection: sqlite3.Connection) -> None:
        """A versão é lida de novo depois da reserva: outro processo pode ter acabado de atualizar o banco.

        Em qualquer falha, fechar a conexão desfaz a transação.
        """
        copy: Path | None = None
        try:
            connection.execute("BEGIN IMMEDIATE")
            version = self._version(connection)
            pending = self._MIGRATIONS[version:]
            if pending and self._has_tables(connection):
                copy = self._backups.save(version)
            for script in pending:
                connection.executescript(script)
            if pending:
                connection.execute(f"PRAGMA user_version = {len(self._MIGRATIONS)}")
            connection.execute("COMMIT")
        except sqlite3.Error as error:
            raise DatabaseUpdateError(self._failure_message(copy, error)) from error
        if copy:
            self._backups.prune()

    @staticmethod
    def _version(connection: sqlite3.Connection) -> int:
        return connection.execute("PRAGMA user_version").fetchone()[0]

    @staticmethod
    def _has_tables(connection: sqlite3.Connection) -> bool:
        return connection.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] > 0

    @staticmethod
    def _failure_message(copy: Path | None, error: sqlite3.Error) -> str:
        saved = f" Há uma cópia de segurança em {copy.resolve()}." if copy else ""
        return (
            "Não consegui atualizar o banco de vagas para esta versão do programa. Nada foi mudado: os seus dados "
            f"continuam como estavam.{saved} Feche as outras janelas do programa e tente de novo. (Detalhe: {error})"
        )
