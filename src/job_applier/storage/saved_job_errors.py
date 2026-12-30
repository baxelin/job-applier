class JobNotFoundError(Exception):
    """Não existe vaga com esse id."""


class JobChangedError(Exception):
    """A vaga já não é a que a pessoa viu, ou a situação dela não aceita essa mudança."""


class JobHasResponsesError(Exception):
    """A vaga tem retornos da empresa: desfazer o envio poderia devolvê-la à fila."""
