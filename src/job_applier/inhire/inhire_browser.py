import logging
import re
from enum import Enum, auto
from pathlib import Path

from playwright.sync_api import BrowserContext, Playwright
from playwright.sync_api import Error as PlaywrightError

from job_applier.inhire.form_parser import FieldOwner, InHireField, InHireFormParser
from job_applier.linkedin.browser_window import BrowserWindow
from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.form_field import FieldAnswer, FieldKind

logger = logging.getLogger(__name__)


class InHireFormError(Exception):
    """A página da vaga não mostrou o formulário: vaga encerrada ou layout novo."""


class SubmissionState(Enum):
    """O que a página diz sobre a candidatura enquanto a pessoa termina de preencher."""

    WAITING = auto()
    SENT = auto()
    ALREADY_APPLIED = auto()


class InHireBrowser(BrowserWindow):
    """Janela do Firefox na página de uma vaga da InHire, sem login e sem perfil salvo.

    Só abre a página e preenche campos. De propósito, não existe aqui nenhuma ação de anexar arquivo, marcar
    consentimento, avançar ou enviar: o site protege essas etapas com captcha, e quem as faz é a pessoa.
    """

    _FORM = "form:has(input[name='email']), form:has(input[name='name'])"
    _SALARY = "salaryExpectation"
    _CENTS = ",00"
    _ACTION_TIMEOUT_MS = 5_000
    _CHECK_INTERVAL_MS = 500
    _MAX_CHECKS = 10
    _SENT_SIGNS = re.compile(r"inscricao feita com sucesso|sua inscricao foi registrada")
    _ALREADY_APPLIED_SIGNS = re.compile(r"voce ja se inscreveu nesta vaga|voce ja participa dessa vaga")
    _LIVE_HTML_SCRIPT = """
        form => {
            const controls = 'input, select, textarea';
            const copy = form.cloneNode(true);
            const originals = form.querySelectorAll(controls);
            copy.querySelectorAll(controls).forEach((control, index) => {
                const original = originals[index];
                const visible = (original.closest('label') || original).getClientRects().length > 0;
                control.setAttribute('data-live-value', original.value);
                control.setAttribute('data-live-checked', String(original.checked));
                control.setAttribute('data-live-visible', String(visible));
            });
            return copy.outerHTML;
        }
    """

    def __init__(
        self,
        snapshots_dir: Path,
        headless: bool = False,
        form_timeout_ms: int = 15_000,
        parser: InHireFormParser | None = None,
    ) -> None:
        super().__init__(snapshots_dir)
        self._headless = headless
        self._form_timeout_ms = form_timeout_ms
        self._parser = parser or InHireFormParser()

    def _open_context(self, playwright: Playwright) -> BrowserContext:
        browser = playwright.firefox.launch(headless=self._headless)
        return browser.new_context(
            locale="pt-BR", timezone_id="America/Sao_Paulo", viewport={"width": 1366, "height": 860}
        )

    def open_job(self, url: str) -> PageSnapshot:
        with self._reading(url):
            self._go_to(url)
            self._appears(self._FORM, self._form_timeout_ms)
            return self._snapshot()

    def read_form(self) -> tuple[InHireField, ...]:
        """Os campos visíveis, lidos quando a página para de mudar (perguntas da empresa chegam depois do resto)."""
        previous: tuple[InHireField, ...] = ()
        for _ in range(self._MAX_CHECKS):
            fields = self._read_fields()
            if fields and fields == previous:
                return fields
            previous = fields
            self._current_page().wait_for_timeout(self._CHECK_INTERVAL_MS)
        raise InHireFormError("A página não mostrou o formulário de candidatura (vaga encerrada ou layout novo).")

    def _read_fields(self) -> tuple[InHireField, ...]:
        form = self._current_page().locator(self._FORM).first
        try:
            if not form.count():
                return ()
            return self._parser.parse(form.evaluate(self._LIVE_HTML_SCRIPT, timeout=self._ACTION_TIMEOUT_MS))
        except PlaywrightError as error:
            self.ensure_open()
            logger.info("Não consegui ler o formulário: %s", self._first_line(error))
            return ()

    def fill(self, item: InHireField, answer: FieldAnswer) -> bool:
        """Preenche e relê o campo. Se o site mudou o valor, apaga e devolve False, para a pessoa preencher."""
        try:
            self._apply(item, answer)
            if self._kept(item, answer):
                return True
            if not answer.options:
                self._control(item).fill("", timeout=self._ACTION_TIMEOUT_MS)
        except PlaywrightError as error:
            self.ensure_open()
            logger.info("Não consegui preencher '%s': %s", item.field.question, self._first_line(error))
        return False

    def _apply(self, item: InHireField, answer: FieldAnswer) -> None:
        if not answer.options:
            self._control(item).fill(self._typed(item, answer), timeout=self._ACTION_TIMEOUT_MS)
        elif item.field.kind is FieldKind.SELECT:
            self._control(item).select_option(value=answer.options[0].control, timeout=self._ACTION_TIMEOUT_MS)
        else:
            form = self._current_page().locator(self._FORM).first
            radio = f"input[name={self._quoted(item.name)}][value={self._quoted(answer.options[0].control)}]"
            form.locator(f"label:has({radio})").click(timeout=self._ACTION_TIMEOUT_MS)

    def _typed(self, item: InHireField, answer: FieldAnswer) -> str:
        """A máscara do salário conta centavos: "2400" viraria R$ 24,00."""
        return f"{answer.text}{self._CENTS}" if item.name == self._SALARY else answer.text

    def _kept(self, item: InHireField, answer: FieldAnswer) -> bool:
        current = next((field for field in self._read_fields() if field.name == item.name), None)
        if current is None:
            return False
        if answer.options:
            return current.field.current_answer() == answer.text
        expected, actual = self._typed(item, answer), current.field.value
        if item.name == self._SALARY or (item.owner is FieldOwner.PROFILE and expected.startswith("+")):
            return self._digits(actual) == self._digits(expected)
        return actual.strip() == expected.strip()

    @staticmethod
    def _digits(text: str) -> str:
        return re.sub(r"\D", "", text)

    def _control(self, item: InHireField):
        name = self._quoted(item.name)
        controls = ", ".join(f"{tag}[name={name}]" for tag in ("input", "select", "textarea"))
        return self._current_page().locator(self._FORM).first.locator(controls).first

    @staticmethod
    def _quoted(value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'

    def submission_state(self) -> SubmissionState:
        """Lança BrowserClosedError se a pessoa fechou a janela."""
        try:
            text = TextNormalizer.normalize(self._current_page().inner_text("body", timeout=self._ACTION_TIMEOUT_MS))
        except PlaywrightError:
            self.ensure_open()
            return SubmissionState.WAITING
        if self._SENT_SIGNS.search(text):
            return SubmissionState.SENT
        if self._ALREADY_APPLIED_SIGNS.search(text):
            return SubmissionState.ALREADY_APPLIED
        return SubmissionState.WAITING

    def save_screenshot(self, path: Path) -> None:
        """O print é só registro: se ele falhar, a candidatura continua."""
        try:
            self._current_page().screenshot(path=path, full_page=True)
        except PlaywrightError as error:
            logger.warning("Não consegui salvar o print: %s", self._first_line(error))
