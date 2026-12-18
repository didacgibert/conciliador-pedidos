"""Lo que hace el programa de Windows, sin la parte visual (así se puede probar con tests).

- revisar: el botón "Revisar pedidos de hoy".
- mensaje_error: traduce los errores a frases que entienda cualquiera en la tienda.
- accesos directos: icono en el escritorio y abrir el programa al encender el ordenador.
- comprobar: prueba rápida del programa ya empaquetado (la usa GitHub al fabricar el .exe).
"""

from __future__ import annotations

import os
import smtplib
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import ajustes as aj
from .diario import Config, Ejecucion, ejecutar
from .plantillas import crear_plantillas

NOMBRE_ACCESO = "Conciliador de pedidos.lnk"


def revisar(ajustes: dict, hoy: date | None = None, carpeta_ajustes: Path = aj.CARPETA,
            **kwargs) -> Ejecucion:
    """Genera el informe de hoy. El correo solo sale la primera vez del día."""
    return ejecutar(aj.a_config(ajustes), hoy=hoy, forzar=True,
                    carpeta_cache=Path(carpeta_ajustes) / "cache", **kwargs)


def mensaje_error(e: Exception) -> str:
    """Una frase clara y qué hacer, en vez del error técnico."""
    if isinstance(e, PermissionError):
        return ("No puedo abrir o guardar un fichero. Si tienes algún Excel abierto, "
                f"ciérralo y vuelve a probar.\n({e.filename or e})")
    if isinstance(e, FileNotFoundError):
        return (f"{e}\n\nRevisa la carpeta en Configuración, o pulsa «Crear plantillas Excel» "
                "para empezar con los ficheros vacíos.")
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return ("El correo no acepta el usuario o la contraseña. Con Gmail hace falta una "
                "«contraseña de aplicación», no la contraseña normal.")
    if isinstance(e, (smtplib.SMTPException, OSError)):
        return ("No he podido enviar el correo: ¿hay conexión a internet? El informe sí se ha "
                f"guardado, y el correo se volverá a intentar la próxima vez.\n({e})")
    if isinstance(e, ValueError):
        return f"Hay un problema con los datos o la configuración:\n{e}"
    return f"Ha fallado algo inesperado: {e}\nLos detalles están en conciliador.log."


def ruta_inicio() -> Path:
    """Carpeta de Windows cuyos accesos se abren al encender el ordenador."""
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def orden_acceso_directo(programa: Path, carpeta_especial: str) -> list[str]:
    """Orden de PowerShell que crea un acceso directo al programa.

    carpeta_especial: "Desktop" (escritorio) o "Startup" (al encender el ordenador).
    """
    def texto(valor) -> str:  # entre comillas simples de PowerShell
        return "'" + str(valor).replace("'", "''") + "'"

    script = (
        f"$destino = Join-Path ([Environment]::GetFolderPath({texto(carpeta_especial)})) "
        f"{texto(NOMBRE_ACCESO)}; "
        "$acceso = (New-Object -ComObject WScript.Shell).CreateShortcut($destino); "
        f"$acceso.TargetPath = {texto(programa)}; "
        f"$acceso.WorkingDirectory = {texto(Path(programa).parent)}; "
        "$acceso.Save()"
    )
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]


def crear_acceso_directo(carpeta_especial: str, programa: Path | None = None) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Los accesos directos solo se pueden crear en Windows.")
    programa = Path(programa or sys.executable)
    subprocess.run(orden_acceso_directo(programa, carpeta_especial), check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def inicio_automatico_activo() -> bool:
    return (ruta_inicio() / NOMBRE_ACCESO).exists()


def activar_inicio_automatico(activar: bool, programa: Path | None = None) -> None:
    if activar:
        crear_acceso_directo("Startup", programa)
    else:
        (ruta_inicio() / NOMBRE_ACCESO).unlink(missing_ok=True)


def abrir(ruta: Path) -> None:
    """Abre un fichero o carpeta con el programa que toque (Excel, Explorador...)."""
    if sys.platform == "win32":
        os.startfile(ruta)  # noqa: S606 (solo existe en Windows)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(ruta)], check=False)


def comprobar(carpeta: Path | None = None) -> Path:
    """Crea las plantillas en una carpeta temporal y genera un informe con ellas.

    Sin clientes ni correo, así no necesita internet. Devuelve el informe.
    """
    carpeta = Path(carpeta or tempfile.mkdtemp(prefix="conciliador_"))
    crear_plantillas(carpeta)
    ficheros = {n: carpeta / f"{n}.xlsx" for n in ["pedidos", "llegadas", "entregas", "montaje"]}
    ficheros["clientes"] = carpeta / "sin_clientes.xlsx"
    config = Config(ficheros=ficheros, carpeta_informes=carpeta / "Informes")
    ejecucion = ejecutar(config, hoy=date(2026, 1, 15), forzar=True)
    if not ejecucion.informe.exists():
        raise RuntimeError("No se ha creado el informe")
    return ejecucion.informe
