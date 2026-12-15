from job_applier.web.http import Request, Response
from job_applier.web.router import Router


class TestRouter:
    def test_dispatches_by_method_and_path(self):
        router = Router()
        router.get("/", lambda request: Response.html("painel"))
        router.post("/", lambda request: Response.html("enviado"))

        assert router.dispatch(Request("GET", "/")).body == b"painel"
        assert router.dispatch(Request("POST", "/")).body == b"enviado"
        assert router.dispatch(Request("GET", "/outra")).status == 404
