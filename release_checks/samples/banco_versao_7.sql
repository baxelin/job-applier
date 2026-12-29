-- Banco com dados fictícios no formato da v0.1.0 (versão 7), criado pelo código daquela versão.
-- Não atualizar junto com as migrações: ele representa o que já existe no computador de quem usa o programa.
BEGIN TRANSACTION;
CREATE TABLE "job_applications" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_key TEXT NOT NULL UNIQUE,
            company TEXT NOT NULL,
            title TEXT NOT NULL,
            location TEXT,
            url TEXT,
            description TEXT,
            locale TEXT NOT NULL,
            focus TEXT NOT NULL,
            is_unwanted_role INTEGER NOT NULL,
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
        , external_apply_url TEXT, applied_at TEXT);
INSERT INTO "job_applications" VALUES(1,'https://www.linkedin.com/jobs/view/9000000001','Empresa Fictícia Alfa','Desenvolvedora Júnior','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000001','Vaga fictícia da Empresa Fictícia Alfa.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]','data/cvs/2026-12-28_Empresa_Fictícia_Alfa.pdf','candidatura_simplificada',12,'2026-12-27','cv_gerado',NULL,'2026-12-28T10:01:00','2026-12-28T10:01:00',NULL,NULL);
INSERT INTO "job_applications" VALUES(2,'https://www.linkedin.com/jobs/view/9000000002','Empresa Fictícia Beta','Pessoa Desenvolvedora Python Júnior','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000002','Vaga fictícia da Empresa Fictícia Beta.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]','data/cvs/2026-12-28_Empresa_Fictícia_Beta.pdf','candidatura_simplificada',NULL,NULL,'candidatura_enviada','Candidatura enviada e confirmada.','2026-12-28T10:02:00','2026-12-28T11:00:00',NULL,'2026-12-28T11:00:00');
INSERT INTO "job_applications" VALUES(3,'https://www.linkedin.com/jobs/view/9000000003','Empresa Fictícia Gama','Estágio em Programação','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000003','Vaga fictícia da Empresa Fictícia Gama.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]','data/cvs/2026-12-28_Empresa_Fictícia_Gama.pdf','candidatura_simplificada',NULL,NULL,'pendente_pergunta','Perguntas sem resposta: 2','2026-12-28T10:03:00','2026-12-28T10:03:00',NULL,NULL);
INSERT INTO "job_applications" VALUES(4,'https://www.linkedin.com/jobs/view/9000000004','Empresa Fictícia Delta','Analista DevOps Júnior','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000004','Vaga fictícia da Empresa Fictícia Delta.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]','data/cvs/2026-12-28_Empresa_Fictícia_Delta.pdf','site_externo',NULL,NULL,'pendente_aplicar_manualmente',NULL,'2026-12-28T10:04:00','2026-12-28T10:04:00','https://vagas.example.com/delta/4',NULL);
INSERT INTO "job_applications" VALUES(5,'https://www.linkedin.com/jobs/view/9000000005','Empresa Fictícia Épsilon','Desenvolvedor Sênior','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000005','Vaga fictícia da Empresa Fictícia Épsilon.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]',NULL,'candidatura_simplificada',NULL,NULL,'ignorada','Título proibido: sênior','2026-12-28T10:05:00','2026-12-28T10:05:00',NULL,NULL);
INSERT INTO "job_applications" VALUES(6,'https://www.linkedin.com/jobs/view/9000000006','Empresa Fictícia Zeta','Desenvolvedor Back-end Júnior','São Paulo, SP','https://www.linkedin.com/jobs/view/9000000006','Vaga fictícia da Empresa Fictícia Zeta.
Requisitos: Python, Docker e Django.
"Ambiente d''água" — sem vínculo real.','pt','dev',0,75,'["Python", "Docker"]','["Django"]','data/cvs/2026-12-28_Empresa_Fictícia_Zeta.pdf','candidatura_simplificada',NULL,NULL,'erro','O formulário não abriu.','2026-12-28T10:06:00','2026-12-28T10:06:00',NULL,NULL);
CREATE TABLE scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            reason TEXT,
            jobs_seen INTEGER NOT NULL,
            jobs_recorded INTEGER NOT NULL
        );
INSERT INTO "scan_runs" VALUES(1,'2026-12-28T10:00:00','2026-12-28T11:45:00','concluida','Todas as buscas foram percorridas.',9,6);
CREATE TABLE search_progress (
            search_key TEXT PRIMARY KEY,
            completed_at TEXT NOT NULL
        );
INSERT INTO "search_progress" VALUES('desenvolvedor júnior|São Paulo, SP||','2026-12-28T10:00:00');
CREATE TABLE unknown_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_key TEXT NOT NULL UNIQUE,
            question TEXT NOT NULL,
            occurrences INTEGER NOT NULL,
            last_application_id INTEGER REFERENCES job_applications(id),
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        , field_kind TEXT, options TEXT NOT NULL DEFAULT '[]');
INSERT INTO "unknown_questions" VALUES(1,'voce tem disponibilidade para viagens?','Você tem disponibilidade para viagens?',1,3,'2026-12-28T11:30:00','2026-12-28T11:30:00','opcao_unica','["Sim", "Não"]');
INSERT INTO "unknown_questions" VALUES(2,'qual e o seu maior orgulho profissional?','Qual é o seu maior orgulho profissional?',1,3,'2026-12-28T11:30:00','2026-12-28T11:30:00','texto','[]');
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('job_applications',6);
INSERT INTO "sqlite_sequence" VALUES('unknown_questions',2);
INSERT INTO "sqlite_sequence" VALUES('scan_runs',1);
COMMIT;
PRAGMA user_version = 7;
