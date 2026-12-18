"""Programa con ventana para el ordenador de la tienda (Windows).

Al abrirlo revisa los pedidos de hoy, enseña el resumen y guarda el informe. El correo con
el resumen sale solo la primera vez del día. Todo se configura desde la propia ventana.

Uso: python -m conciliador.ventana   (o Conciliador.exe en Windows)
"""

from __future__ import annotations

import logging
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__
from . import ajustes as aj
from . import escritorio as es
from .plantillas import crear_plantillas

log = logging.getLogger("conciliador")
TITULO = "Conciliador de pedidos"


class Ventana:
    def __init__(self, raiz: tk.Tk):
        self.raiz = raiz
        self.ajustes = aj.leer_ajustes()
        self.informe: Path | None = None
        raiz.title(f"{TITULO} {__version__}")
        raiz.geometry("760x560")
        raiz.minsize(600, 400)

        botones = ttk.Frame(raiz, padding=10)
        botones.pack(fill="x")
        self.boton_revisar = ttk.Button(botones, text="Revisar pedidos de hoy",
                                        command=self.revisar)
        self.boton_revisar.pack(side="left", ipadx=10, ipady=6)
        self.boton_informe = ttk.Button(botones, text="Abrir informe", command=self.abrir_informe,
                                        state="disabled")
        self.boton_informe.pack(side="left", padx=6, ipady=6)
        ttk.Button(botones, text="Abrir carpeta de los Excel",
                   command=self.abrir_datos).pack(side="left", ipady=6)
        ttk.Button(botones, text="Configuración", command=self.configurar).pack(side="right",
                                                                                 ipady=6)

        self.estado = tk.StringVar()
        ttk.Label(raiz, textvariable=self.estado, padding=(10, 0)).pack(fill="x")
        self.texto = ScrolledText(raiz, wrap="word", font=("Consolas", 10), padx=8, pady=8)
        self.texto.pack(fill="both", expand=True, padx=10, pady=10)

        if aj.configurado(self.ajustes):
            raiz.after(300, self.revisar)  # al abrir el programa, revisa directamente
        else:
            self.mostrar("Bienvenida.\n\nPara empezar, pulsa «Configuración» y elige la carpeta "
                         "donde están (o estarán) los Excel de pedidos, llegadas y entregas.")
            raiz.after(300, self.configurar)

    # --- Pantalla principal ---------------------------------------------------------------

    def mostrar(self, texto: str) -> None:
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("1.0", texto)
        self.texto.configure(state="disabled")

    def revisar(self) -> None:
        """Lanza la revisión en segundo plano para que la ventana no se quede colgada."""
        if not aj.configurado(self.ajustes):
            self.configurar()
            return
        self.boton_revisar.configure(state="disabled")
        self.estado.set("Revisando pedidos... (la primera vez puede tardar un minuto: "
                        "busca las direcciones en el mapa)")
        resultado: dict = {}

        def trabajo():
            try:
                resultado["ok"] = es.revisar(self.ajustes)
            except Exception as e:  # se enseña en la ventana y queda en el log
                log.exception("La revisión ha fallado")
                resultado["error"] = e

        hilo = threading.Thread(target=trabajo, daemon=True)
        hilo.start()
        self._esperar(hilo, resultado)

    def _esperar(self, hilo: threading.Thread, resultado: dict) -> None:
        if hilo.is_alive():
            self.raiz.after(200, self._esperar, hilo, resultado)
            return
        self.boton_revisar.configure(state="normal")
        if "error" in resultado:
            self.estado.set("No se ha podido completar la revisión.")
            self.mostrar(es.mensaje_error(resultado["error"]))
            return
        ejecucion = resultado["ok"]
        self.informe = ejecucion.informe
        self.boton_informe.configure(state="normal")
        correo = " Correo enviado." if ejecucion.correo_enviado else ""
        self.estado.set(f"Informe guardado: {ejecucion.informe.name}.{correo}")
        self.mostrar(ejecucion.resumen.replace("El informe completo va adjunto.",
                                               "Pulsa «Abrir informe» para verlo entero."))

    def abrir_informe(self) -> None:
        if self.informe and self.informe.exists():
            es.abrir(self.informe)

    def abrir_datos(self) -> None:
        if aj.configurado(self.ajustes):
            es.abrir(Path(self.ajustes["carpeta_datos"]))
        else:
            self.configurar()

    def configurar(self) -> None:
        Configuracion(self)


class Configuracion:
    """Ventana de ajustes: carpetas, jornada y correo."""

    CAMPOS = [  # (clave, etiqueta)
        ("hora_salida", "Hora de salida de la furgoneta"),
        ("hora_limite", "Hora límite de la jornada"),
        ("dias_propuesta", "Días en los que buscar hueco"),
    ]
    CORREO = [
        ("usuario", "Correo que envía el resumen"),
        ("contrasena", "Contraseña de aplicación"),
        ("destinatarios", "Enviar a (separados por comas)"),
        ("servidor", "Servidor"),
        ("puerto", "Puerto"),
    ]

    def __init__(self, principal: Ventana):
        self.principal = principal
        a = principal.ajustes
        self.win = tk.Toplevel(principal.raiz)
        self.win.title("Configuración")
        self.win.transient(principal.raiz)
        self.win.grab_set()
        marco = ttk.Frame(self.win, padding=12)
        marco.pack(fill="both", expand=True)
        marco.columnconfigure(1, weight=1)
        self.vars: dict[str, tk.StringVar] = {}
        fila = 0

        def titulo(texto):
            nonlocal fila
            ttk.Label(marco, text=texto, font=("Segoe UI", 10, "bold")).grid(
                row=fila, column=0, columnspan=3, sticky="w", pady=(10, 4))
            fila += 1

        def campo(clave, etiqueta, valor, carpeta=False, secreto=False):
            nonlocal fila
            self.vars[clave] = tk.StringVar(value=str(valor))
            ttk.Label(marco, text=etiqueta).grid(row=fila, column=0, sticky="w", padx=(0, 8))
            ttk.Entry(marco, textvariable=self.vars[clave], width=48,
                      show="•" if secreto else "").grid(row=fila, column=1, sticky="ew", pady=2)
            if carpeta:
                ttk.Button(marco, text="Elegir...",
                           command=lambda: self.elegir(clave)).grid(row=fila, column=2, padx=4)
            fila += 1

        titulo("Carpetas")
        campo("carpeta_datos", "Carpeta de los Excel", a["carpeta_datos"], carpeta=True)
        campo("carpeta_informes", "Carpeta de informes (opcional)", a["carpeta_informes"],
              carpeta=True)
        titulo("Reparto")
        for clave, etiqueta in self.CAMPOS:
            campo(clave, etiqueta, a[clave])
        titulo("Correo con el resumen (opcional)")
        for clave, etiqueta in self.CORREO:
            campo(f"correo.{clave}", etiqueta, a["correo"][clave], secreto=clave == "contrasena")

        self.inicio = tk.BooleanVar(value=sys.platform == "win32" and es.inicio_automatico_activo())
        if sys.platform == "win32":
            titulo("Windows")
            ttk.Checkbutton(marco, text="Abrir el programa al encender el ordenador",
                            variable=self.inicio).grid(row=fila, column=0, columnspan=3,
                                                       sticky="w")
            fila += 1

        pie = ttk.Frame(marco)
        pie.grid(row=fila, column=0, columnspan=3, sticky="ew", pady=(16, 0))
        ttk.Button(pie, text="Crear plantillas Excel", command=self.plantillas).pack(side="left")
        if sys.platform == "win32":
            ttk.Button(pie, text="Crear icono en el escritorio",
                       command=self.icono).pack(side="left", padx=6)
        ttk.Button(pie, text="Guardar", command=self.guardar).pack(side="right")
        ttk.Button(pie, text="Cancelar", command=self.win.destroy).pack(side="right", padx=6)

    def recoger(self) -> dict:
        nuevos = aj.leer_ajustes()
        for clave, var in self.vars.items():
            valor = var.get().strip()
            if clave.startswith("correo."):
                nuevos["correo"][clave.removeprefix("correo.")] = valor
            else:
                nuevos[clave] = valor
        return nuevos

    def elegir(self, clave: str) -> None:
        carpeta = filedialog.askdirectory(parent=self.win, initialdir=self.vars[clave].get() or None)
        if carpeta:
            self.vars[clave].set(str(Path(carpeta)))

    def plantillas(self) -> None:
        carpeta = self.vars["carpeta_datos"].get().strip()
        if not carpeta:
            messagebox.showwarning(TITULO, "Primero elige la carpeta de los Excel.", parent=self.win)
            return
        creadas, existentes = crear_plantillas(carpeta)
        texto = "Creadas: " + (", ".join(p.name for p in creadas) or "ninguna")
        if existentes:
            texto += "\nYa existían (no se han tocado): " + ", ".join(p.name for p in existentes)
        messagebox.showinfo(TITULO, texto + "\n\nBorra la fila de ejemplo de cada Excel antes "
                            "de llenarlos.", parent=self.win)

    def icono(self) -> None:
        try:
            es.crear_acceso_directo("Desktop")
            messagebox.showinfo(TITULO, "Icono creado en el escritorio.", parent=self.win)
        except Exception as e:
            messagebox.showerror(TITULO, f"No se ha podido crear el icono: {e}", parent=self.win)

    def guardar(self) -> None:
        nuevos = self.recoger()
        errores = aj.validar(nuevos)
        if errores:
            messagebox.showwarning(TITULO, "\n".join(errores), parent=self.win)
            return
        nuevos["dias_propuesta"] = int(nuevos["dias_propuesta"])
        nuevos["correo"]["puerto"] = int(nuevos["correo"]["puerto"] or 587)
        aj.guardar_ajustes(nuevos)
        if sys.platform == "win32" and self.inicio.get() != es.inicio_automatico_activo():
            try:
                es.activar_inicio_automatico(self.inicio.get())
            except Exception as e:
                messagebox.showerror(TITULO, f"No se ha podido cambiar el inicio automático: {e}",
                                     parent=self.win)
        self.principal.ajustes = nuevos
        self.win.destroy()
        self.principal.revisar()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    aj.CARPETA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(aj.CARPETA / "conciliador.log", encoding="utf-8")])
    if "--comprobar" in argv:  # prueba sin ventana, la usa GitHub al fabricar el .exe
        try:
            log.info("Comprobación correcta: %s", es.comprobar())
        except Exception:  # sin ventana de error: que quede en el log y acabe
            log.exception("La comprobación ha fallado")
            return 1
        return 0
    raiz = tk.Tk()
    Ventana(raiz)
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
