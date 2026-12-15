from collections.abc import Callable

from job_applier.linkedin.linkedin_browser import LinkedInBrowser


class LoginCommand:
    """Abre o LinkedIn no perfil persistente para o login manual; a sessão fica salva para as próximas execuções."""

    NOVNC_URL = "http://localhost:6080/vnc.html?autoconnect=1&resize=scale"

    def __init__(
        self, browser_factory: Callable[[], LinkedInBrowser], timeout_minutes: int, in_container: bool = False
    ) -> None:
        self._browser_factory = browser_factory
        self._timeout_minutes = timeout_minutes
        self._in_container = in_container

    def run(self) -> int:
        with self._browser_factory() as browser:
            if browser.is_logged_in():
                print("Você já está logado no LinkedIn. Nada a fazer.")
                return 0

            print(f"{self._where_to_log_in()}\nAguardando até {self._timeout_minutes} minutos...")
            if browser.wait_for_login(self._timeout_minutes * 60):
                print("Login concluído. A sessão ficou salva no perfil do navegador.")
                return 0

        print("Tempo esgotado sem login. Rode o comando de novo quando quiser tentar.")
        return 1

    def _where_to_log_in(self) -> str:
        if self._in_container:
            return f"Abra {self.NOVNC_URL} no seu navegador e faça o login no LinkedIn pelo Firefox que aparece lá."
        return "Faça o login no LinkedIn na janela do Firefox que acabou de abrir."
