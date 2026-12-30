import pytest

from job_applier.inhire.inhire_browser import InHireBrowser, InHireFormError, SubmissionState
from job_applier.linkedin.browser_window import BrowserClosedError
from job_applier.models.form_field import FieldAnswer, FieldKind
from tests.inhire import pages


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    with InHireBrowser(tmp_path_factory.mktemp("debug"), headless=True, form_timeout_ms=1_500) as opened:
        yield opened


@pytest.fixture
def open_page(browser, tmp_path):
    def build(html: str) -> InHireBrowser:
        path = tmp_path / "vaga.html"
        path.write_text(html, encoding="utf-8")
        browser.open_job(path.as_uri())
        return browser

    return build


def named(browser: InHireBrowser, name: str):
    return next(item for item in browser.read_form() if item.name == name)


class TestInHireBrowser:
    def test_reads_only_visible_fields_with_their_current_values(self, open_page):
        browser = open_page(pages.job_page(pages.BASIC, pages.REFERRAL, pages.DIVERSITY_TAB))

        fields = {item.name: item.field for item in browser.read_form()}

        assert list(fields) == ["name", "email", "phone", "linkedinUsername", "isIndication"]
        assert fields["phone"].value == "+55"
        assert fields["isIndication"].current_answer() == "Não"

    def test_fills_text_and_radio_and_confirms_the_value_stayed(self, open_page):
        browser = open_page(pages.job_page(pages.BASIC, pages.CONTRACT_TYPE))
        contract = named(browser, "contractType")

        assert browser.fill(named(browser, "name"), FieldAnswer(text="Maria Exemplo"))
        assert browser.fill(contract, FieldAnswer.choosing(contract.field.options[1]))

        assert named(browser, "name").field.value == "Maria Exemplo"
        assert named(browser, "contractType").field.current_answer() == "PJ"

    def test_salary_mask_in_cents_receives_the_whole_amount(self, open_page):
        """O campo conta centavos: digitar 2400 deixaria R$ 24,00 na candidatura."""
        browser = open_page(pages.job_page(pages.NAME, pages.salary()))

        assert browser.fill(named(browser, "salaryExpectation"), FieldAnswer(text="2400"))

        assert named(browser, "salaryExpectation").field.value == "R$ 2.400,00"

    def test_value_that_the_site_changed_is_cleared_and_reported(self, open_page):
        html = pages.job_page(pages.NAME, pages.salary()).replace("cents / 100", "cents / 1000")
        browser = open_page(html)

        assert not browser.fill(named(browser, "salaryExpectation"), FieldAnswer(text="2400"))

        assert "2.4" not in named(browser, "salaryExpectation").field.value

    def test_number_question_is_filled(self, open_page):
        question = '<div><label for="q1">Anos com Python<span>*</span></label><input id="q1" name="q1" type="number"></div>'
        browser = open_page(pages.job_page(pages.NAME, question))
        field = named(browser, "q1")

        assert field.field.kind is FieldKind.NUMBER
        assert browser.fill(field, FieldAnswer(text="2"))

    @pytest.mark.parametrize(
        ("message", "state"),
        [
            (pages.SENT, SubmissionState.SENT),
            ("Houve um erro ao enviar o formulário. Sua inscrição foi registrada, mas o adicional não.", SubmissionState.SENT),
            (pages.ALREADY_APPLIED, SubmissionState.ALREADY_APPLIED),
            ("Você já participa dessa vaga", SubmissionState.ALREADY_APPLIED),
            ("Não foi possível concluir sua candidatura.", SubmissionState.WAITING),
        ],
    )
    def test_recognizes_the_site_messages_after_the_person_submits(self, open_page, message, state):
        browser = open_page(pages.job_page(pages.NAME, after_submit=message))
        assert browser.submission_state() is SubmissionState.WAITING

        browser._current_page().locator("button[type=submit]").click()

        assert browser.submission_state() is state

    def test_page_without_the_form_is_an_error(self, open_page):
        browser = open_page(pages.CLOSED_PAGE)

        with pytest.raises(InHireFormError):
            browser.read_form()

    def test_has_no_way_to_submit_or_attach(self):
        """Quem anexa o CV, aceita os termos e envia é a pessoa: o navegador nem oferece essas ações."""
        public = {name for name in dir(InHireBrowser) if not name.startswith("_")}

        assert not {name for name in public if any(word in name for word in ("submit", "upload", "attach", "click"))}

    def test_closed_window_is_reported(self, browser, open_page):
        open_page(pages.job_page(pages.NAME))
        browser._current_page().close()
        try:
            with pytest.raises(BrowserClosedError):
                browser.submission_state()
        finally:
            browser._page = browser._context.new_page()
