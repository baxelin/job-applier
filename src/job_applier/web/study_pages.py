from collections.abc import Callable
from urllib.parse import urlencode

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.reporting.study_guide import StudyGuideBuilder
from job_applier.web.area_names import AreaNames
from job_applier.web.http import Request, Response
from job_applier.web.job_list import Situations
from job_applier.web.router import Router
from job_applier.web.study_slice import StudySlice


class StudyPages:
    """Tela "O que estudar": só lê o banco. Cada número leva à tela Vagas com as mesmas vagas."""

    PATH = "/estudar"
    FIRST_ROWS = 20

    def __init__(
        self, builder: StudyGuideBuilder, base_data_loader: BaseDataLoader, render: Callable[..., Response]
    ) -> None:
        self._builder = builder
        self._area_names = AreaNames(base_data_loader)
        self._render = render

    def register(self, router: Router) -> None:
        router.get(self.PATH, self._show)

    def _show(self, request: Request) -> Response:
        try:
            guide = self._builder.build(request.query.get("area", ""))
        except DataFileError:
            return self._render("estudar.html", guide=None)
        names = self._area_names.load()
        return self._render(
            "estudar.html",
            guide=guide,
            first_rows=self.FIRST_ROWS,
            area_name=lambda area: AreaNames.describe(area, names),
            area_url=lambda area: f"{self.PATH}?{urlencode({'area': area})}" if area else self.PATH,
            term_url=lambda term: self._jobs_url(StudySlice(term=term.id, area=guide.area)),
            word_url=lambda word: self._jobs_url(StudySlice(word=word.id, area=guide.area)),
        )

    @staticmethod
    def _jobs_url(chosen: StudySlice) -> str:
        return f"/vagas?{urlencode({'situacao': Situations.EVERY.id, **chosen.params})}"
