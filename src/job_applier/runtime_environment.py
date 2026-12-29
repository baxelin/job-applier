from pathlib import Path


class RuntimeEnvironment:
    """Onde o programa está rodando: no container do Docker (Firefox numa tela virtual, visto pelo noVNC) ou
    direto no computador (Windows), com a janela do Firefox aberta na tela."""

    def __init__(self, docker_marker: Path = Path("/.dockerenv")) -> None:
        self._docker_marker = docker_marker

    @property
    def name(self) -> str:
        return "docker" if self.in_container() else "computador"

    def in_container(self) -> bool:
        return self._docker_marker.exists()
