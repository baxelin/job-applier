from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.job_application import UnknownQuestion
from job_applier.reporting.daily_summary import DailySummary


class DailyReportText:
    """Texto curto do resumo do dia, para o terminal. Pendências zeradas não aparecem."""

    def render(self, summary: DailySummary) -> str:
        lines = [f"Resumo de {summary.day:%d/%m/%Y}", f"Enviadas: {len(summary.sent)}"]
        lines += [f"  - {item.company}: {item.title}" for item in summary.sent]
        lines.append(f"Vagas novas: {summary.seen} ({summary.with_resume} com CV, {summary.skipped} ignoradas)")
        lines += ["", *self._waiting(summary)]
        if summary.has_responses:
            lines += ["", *self._responses(summary)]
        if summary.open_questions:
            lines += ["", "Perguntas que travam vagas (responda no painel, em Perguntas pendentes):"]
            lines += [self._question(question, summary) for question in summary.open_questions]
        if summary.answered_questions:
            lines += ["", f"Perguntas já respondidas, esperando nova tentativa: {len(summary.answered_questions)}"]
        return "\n".join(lines)

    @staticmethod
    def _waiting(summary: DailySummary) -> list[str]:
        items = [
            (summary.ready_to_send, 'prontas para enviar: rode "aplicar"'),
            (summary.manual_pending, 'para você se candidatar (planilha, colunas "Link para aplicar" e "Link da vaga")'),
            (summary.inhire_pending, 'na InHire: rode "inhire", o robô preenche e você anexa o CV e envia'),
            (
                summary.question_pending,
                f"pendentes de pergunta: {summary.question_answered} já com resposta "
                f'(rode "aplicar --repetir-pendentes") e {summary.question_waiting} esperando a sua resposta',
            ),
            (
                summary.inhire_question_pending,
                f"da InHire pendentes de pergunta: {summary.inhire_question_answered} já com resposta "
                f'(rode "inhire") e {summary.inhire_question_waiting} esperando a sua resposta',
            ),
        ]
        waiting = [f"  - {count} {text}" for count, text in items if count]
        if summary.to_check:
            waiting.append(
                f"  - {len(summary.to_check)} sem botão de candidatura reconhecido: conferir no LinkedIn como se "
                "candidatar (o robô não tenta)"
            )
            waiting += [f"      {item.company}: {item.title} ({item.url})" for item in summary.to_check]
        if summary.unconfirmed:
            waiting.append(
                f"  - {len(summary.unconfirmed)} com envio sem confirmação: conferir no site se a candidatura "
                "foi enviada (o robô não repete)"
            )
            waiting += [f"      {item.company}: {item.title} ({item.apply_page})" for item in summary.unconfirmed]
        if summary.failed:
            waiting.append(f"  - {len(summary.failed)} com erro: conferir no LinkedIn antes de tentar de novo")
        waiting += [f"      {item.company}: {item.title}" for item in summary.failed]
        return ["Esperando por você:", *waiting] if waiting else ["Nada esperando por você."]

    @staticmethod
    def _responses(summary: DailySummary) -> list[str]:
        """Só aparece depois do primeiro retorno registrado."""
        labels = ApplicationLabels.RESPONSE
        lines = ["Retorno das empresas:"]
        lines += [f"  - {labels[stage]}: {count}" for stage, count in summary.responses.items() if count]
        if summary.without_response:
            lines.append(f"  - Sem retorno: {summary.without_response}")
        if summary.responses_of_the_day:
            lines.append("Com a data deste dia:")
        lines += [f"  - {job.company}: {job.title} ({labels[item.stage]})" for job, item in summary.responses_of_the_day]
        return lines

    @staticmethod
    def _question(question: UnknownQuestion, summary: DailySummary) -> str:
        new = " [nova]" if question.first_seen_at.date() == summary.day else ""
        manual = "" if question.is_answerable else " [só no LinkedIn]"
        return f'  - "{question.question}" ({question.occurrences}x, última: {question.last_company}){new}{manual}'
