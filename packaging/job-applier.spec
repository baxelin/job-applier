# Gera dist/job-applier/job-applier.exe (pasta única, sem instalar Python).
# Antes, com o pacote instalado: PLAYWRIGHT_BROWSERS_PATH=0 playwright install firefox
# (o Firefox fica dentro do pacote do Playwright e vai junto no .exe).
from PyInstaller.utils.hooks import collect_data_files

analysis = Analysis(
    ["launcher.py"],
    datas=collect_data_files("job_applier"),
    excludes=["pytest", "tkinter"],
)
archive = PYZ(analysis.pure)
program = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="job-applier",
    console=True,
)
COLLECT(program, analysis.binaries, analysis.datas, name="job-applier")
