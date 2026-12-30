from collections.abc import Callable
from datetime import date
from pathlib import PurePosixPath

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.base import Locale
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.reporting.study_guide import StudyGuideBuilder
from job_applier.resume.resume_file_namer import ResumeFileNamer
from job_applier.resume.resume_upload_file import MissingResumeError
from job_applier.resume.saved_resumes import SavedResumes
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.pending_jobs import PendingJobs
from job_applier.web.area_names import AreaNames
from job_applier.web.company_response_pages import CompanyResponsePages
from job_applier.web.http import Request, Response
from job_applier.web.job_list import JobFilter, JobList
from job_applier.web.job_marking_pages import JobMarkingPages
from job_applier.web.router import Router
from job_applier.web.statistics_slice import StatisticsSlice
from job_applier.web.study_slice import StudySlice


class JobPages:
    """Telas das vagas: a lista com filtros e o PDF do CV. Só leem o banco; quem muda é JobMarkingPages e
    CompanyResponsePages."""

    def __init__(
        self,
        applications: ApplicationRepository,
        resumes: SavedResumes,
        base_data_loader: BaseDataLoader,
        study_guide: StudyGuideBuilder,
        pending_jobs: PendingJobs,
        render: Callable[..., Response],
        today: Callable[[], date],
    ) -> None:
        self._applications = applications
        self._resumes = resumes
        self._base_data_loader = base_data_loader
        self._study_guide = study_guide
        self._pending_jobs = pending_jobs
        self._render = render
        self._today = today
        self._namer = ResumeFileNamer()

    def register(self, router: Router) -> None:
        router.get("/vagas", self._list)
        router.get("/vagas/cv", self._resume)

    def _list(self, request: Request) -> Response:
        jobs = self._pending_jobs.with_answers_checked(self._applications.list_all())
        chosen = JobFilter.from_query(request.query)
        asking = self._study_guide.jobs_asking(chosen.study.term, chosen.study.word, chosen.study.area)
        return self._render(
            "vagas.html",
            list=JobList(jobs, chosen, self._today(), asking),
            slice_labels=self._slice_labels(chosen.slice),
            study_labels=[] if asking is None else self._study_labels(chosen.study),
            changed=next((job for job in jobs if str(job.id) == request.query.get("mudou")), None),
            sheet_is_open="planilha" in request.query,
            marking_links=lambda job: JobMarkingPages.links_for(job, chosen),
            response_url=lambda job: CompanyResponsePages.link_for(job, chosen),
            response_labels=ApplicationLabels.RESPONSE,
            situation_of=ApplicationLabels.situation_of,
            note_of=self._note_of,
            has_resume=self._resumes.has,
        )

    def _slice_labels(self, chosen: StatisticsSlice) -> list[str]:
        """O recorte das Estatísticas em palavras; vazio quando a lista não veio de lá."""
        labels = [part.label for part in (chosen.week, chosen.measure, chosen.reason) if part]
        if chosen.area:
            labels.insert(0, f"Área: {AreaNames.describe(chosen.area, AreaNames(self._base_data_loader).load())}")
        return [chosen.search_label, *labels] if chosen.search else labels

    def _study_labels(self, chosen: StudySlice) -> list[str]:
        glossary = self._base_data_loader.load().glossary
        names = {term.id: term.name for term in glossary.terms}
        labels = [f"Citam {chosen.word}" if chosen.word else f"Pedem {names[chosen.term]}"]
        if chosen.area in {area.id for area in glossary.wanted_areas()}:
            labels.append(f"Área: {AreaNames.describe(chosen.area, AreaNames(self._base_data_loader).load())}")
        return labels

    def _resume(self, request: Request) -> Response:
        job_id = request.query.get("id", "")
        job = self._applications.find(job_id)
        if job is None:
            return self._render("vaga_erro.html", status=404, problem="Vaga não encontrada.")
        try:
            content = self._resumes.read(job)
        except MissingResumeError:
            return self._render(
                "vaga_erro.html", status=404, job=job, problem="O PDF do CV desta vaga não está mais na pasta data/cvs."
            )
        return Response.pdf(content, self._file_name(job), inline="ver" in request.query)

    def _file_name(self, job: JobApplication) -> str:
        """O nome neutro que a empresa deve ver; sem um perfil válido, o nome do histórico."""
        try:
            return self._namer.upload_name(self._base_data_loader.load().resume.contact, Locale(job.locale))
        except (DataFileError, ValueError):
            return f"{self._namer.slug(PurePosixPath(job.resume_path).stem)}.pdf"

    @staticmethod
    def _note_of(job: JobApplication) -> str | None:
        if job.notes or job.status is not ApplicationStatus.SKIPPED:
            return job.notes
        return "Área recusada." if job.is_unwanted_role else "Motivo não registrado."
