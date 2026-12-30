from collections.abc import Callable
from datetime import date
from urllib.parse import urlencode

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.models.job_application import ApplicationStatus
from job_applier.reporting.response_rate import ResponseMeasure, ResponseRate
from job_applier.reporting.statistics import StatisticsBuilder
from job_applier.web.area_names import AreaNames
from job_applier.web.http import Request, Response
from job_applier.web.job_list import JobFilter, Situations
from job_applier.web.router import Router
from job_applier.web.statistics_slice import StatisticsSlice


class StatisticsPages:
    """Tela das estatísticas: só lê o banco. Cada número leva à tela Vagas com o mesmo recorte."""

    PATH = "/estatisticas"

    def __init__(
        self,
        builder: StatisticsBuilder,
        base_data_loader: BaseDataLoader,
        render: Callable[..., Response],
        today: Callable[[], date],
    ) -> None:
        self._builder = builder
        self._area_names = AreaNames(base_data_loader)
        self._render = render
        self._today = today

    def register(self, router: Router) -> None:
        router.get(self.PATH, self._show)

    def _show(self, request: Request) -> Response:
        names = self._area_names.load()
        return self._render(
            "estatisticas.html",
            statistics=self._builder.build(self._today()),
            rules=ResponseRate,
            measures=ResponseMeasure,
            area_name=lambda focus: AreaNames.describe(focus, names),
            search_name=lambda name: name or StatisticsSlice.NO_SEARCH_LABEL,
            platform_name=lambda name: name or JobFilter.NO_PLATFORM_LABEL,
            of_search=lambda name: {"origem": name or StatisticsSlice.NO_SEARCH},
            of_area=lambda focus: {"area": focus},
            of_platform=lambda name: {"onde": name or JobFilter.NO_PLATFORM},
            sent_url=lambda group, **more: self._url(ApplicationStatus.APPLIED.value, **group, **more),
            skipped_url=lambda **more: self._url(ApplicationStatus.SKIPPED.value, **more),
            found_url=lambda group: self._url(Situations.EVERY.id, **group),
            discarded_url=self._url(Situations.DISCARDED.id),
        )

    @staticmethod
    def _url(situation: str, **filters: str) -> str:
        return f"/vagas?{urlencode({'situacao': situation, **filters})}"
