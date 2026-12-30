from job_applier.linkedin.session_guard import SessionGuard


class InHireGuard(SessionGuard):
    """Para a execução quando a InHire abre com uma tela de verificação no lugar da vaga."""

    _URL_SIGNS = ()
    _TEXT_SIGNS = tuple(
        (sign, "A InHire pediu uma verificação de segurança (captcha). Candidate-se pelo seu navegador.")
        for sign in (
            "confirme que voce e humano",
            "verifique se voce e humano",
            "verificando se voce e humano",
            "verify you are human",
            "nao sou um robo",
            "i'm not a robot",
            "just a moment",
        )
    ) + (("access denied", "A InHire recusou o acesso. Candidate-se pelo seu navegador."),)
