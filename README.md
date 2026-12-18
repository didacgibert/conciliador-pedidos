# Conciliador de pedidos

[![tests](https://github.com/didacgibert/conciliador-pedidos/actions/workflows/tests.yml/badge.svg)](https://github.com/didacgibert/conciliador-pedidos/actions/workflows/tests.yml)

Herramienta en Python que cruza **pedidos**, **llegadas de material** y **entregas planificadas** para saber qué pedidos están listos para entregar, cuáles no y qué se está escapando. Después **propone el día de entrega**, **planifica la ruta de reparto** con distancias reales por carretera y **prepara el WhatsApp para cada cliente**.

## En 30 segundos

| | |
| --- | --- |
| **Problema** | En una tienda de mobiliario a medida, el material llega por partes y nadie cruza lo que llega con lo que necesita cada pedido: pedidos completos que nadie entrega y entregas prometidas sin material. |
| **Solución** | Un proceso automático que cada mañana concilia pedidos y material, decide qué se puede enviar, propone el día a cada cliente, calcula la ruta óptima y deja preparados los WhatsApp. El resumen llega por correo. |
| **Resultado del piloto (conciliación)** | Incidencias de material sin detectar: de 4-5 al mes a 0 desde la primera semana. Implantado en 4 semanas. |
| **Tecnología** | Python, pandas, OR-Tools, OpenStreetMap (Nominatim y OSRM), Excel como interfaz, más de 100 tests automáticos. |

## El problema

En muchas pymes que venden bajo pedido (mobiliario, reformas, distribución), el material llega al almacén por partes y se apunta a mano. Nadie cruza lo que llega con lo que necesita cada pedido, y pasan dos cosas:

- Un pedido ya tiene todo el material, pero nadie lo sabe y la entrega no se programa.
- Se promete una entrega y, cuando llega el día, falta material.

Y cuando por fin está todo, queda otro trabajo manual: llamar a cada cliente para acordar el día y decidir en qué orden hacer el reparto.

## Caso real

La lógica de esta herramienta sale de un piloto que hice en 2026 en una empresa de interiorismo y mobiliario a medida de Girona, con unas 30 entregas al mes:

| Indicador | Antes | Después |
| --- | --- | --- |
| Incidencias de material en almacén sin detectar | 4-5 al mes (13-15 % de las entregas) | 0 desde la primera semana |
| Tiempo de implantación | — | 4 semanas |

En la empresa se implantó dentro de las herramientas que el equipo ya usaba. Este repositorio reproduce la misma lógica en Python para que sea reutilizable en cualquier empresa.

El piloto y sus resultados corresponden a la **conciliación** (apartado 1). La regla de viajes, la propuesta de día, la ruta, los WhatsApp y la ejecución diaria se han añadido después en este repositorio y todavía no se han usado en producción.

## Qué hace

El circuito completo, desde que llega el material hasta que el pedido está entregado:

```
Llegadas de material ──► 1. Conciliación ──► 2. ¿Se puede enviar? ──► 3. Propuesta de día ──► WhatsApp al cliente
                                                                                                     │
                         5. WhatsApp con la hora de llegada ◄── 4. Ruta del día ◄── el cliente confirma
                                       │
                                       └──► reparto ──► 6. Se marca como entregado
```

### 1. Conciliación de pedidos

1. Agrupa lo pedido y lo recibido por pedido y producto.
2. Calcula el estado de cada pedido: **LISTO**, **PARCIAL**, **PENDIENTE** o **ENTREGADO**, con el % completado. Un pedido solo está LISTO cuando han llegado todas las unidades de todos sus productos.
3. Genera alertas por prioridad:

| Prioridad | Alerta |
| --- | --- |
| Alta | Pedido listo sin entrega programada |
| Alta | Entrega vencida sin todo el material |
| Media | Entrega en los próximos días sin todo el material |
| Media | Entrega con fecha pasada que nadie ha marcado como entregada |
| Media | Material recibido sin pedido asignado, o con un pedido o producto que no existe |
| Baja | Más material recibido del pedido |

### 2. Regla de envío: viajes pagados

Que un pedido esté LISTO no siempre significa que deba salir ya. Depende de los viajes que ha pagado el cliente (columna `viajes_pagados`):

- **1 viaje** (o sin indicar): se espera a que estén listos **todos** sus pedidos y se lleva todo junto. Así nunca se hace un viaje que no se ha cobrado.
- **2 o más viajes**: cada pedido sale en cuanto está listo.

### 3. Propuesta de día de entrega

Para cada cliente con pedidos listos y sin fecha, prueba los próximos días laborables y **elige el día en que añadirlo a la ruta ya prevista alarga menos la jornada**. Si el cliente ya tiene otra entrega ese día, añadirlo casi no cuesta (misma parada); si hay otro cliente cerca, se agrupan.

La propuesta no se apunta sola: es para confirmarla con el cliente.

### 4. Ruta de reparto del día

Para los pedidos con entrega ese día que se pueden enviar, sale y vuelve a **Girona**:

- **Coordenadas** de cada dirección con Nominatim (OpenStreetMap), con caché local para no repetir consultas.
- **Tiempos y kilómetros reales por carretera** con OSRM. El proveedor se puede cambiar (OpenRouteService, Google) sin tocar el resto.
- **Tiempo en cada parada**: 10 min de descarga + montaje según producto y cantidad.
- **Franjas horarias** del cliente: si la furgoneta llega antes, espera; si llegaría tarde, esa parada no es válida.
- **Mejor orden de visita**:
  - Hasta 10 paradas y una furgoneta: **óptimo exacto** por programación dinámica (en lugar de probar los 3,6 millones de órdenes posibles con 10 paradas, guarda para cada grupo de clientes visitados la hora más temprana a la que se puede terminar).
  - Más paradas o varias furgonetas: **OR-Tools** de Google (problema de rutas con ventanas horarias).
- Si no cabe todo en la jornada, visita el máximo de clientes posible y **avisa de lo que se queda fuera y por qué**.

![Hoja "Ruta" del informe: 4 paradas con hora de llegada, km y enlace de WhatsApp](docs/ruta_4_paradas.png)

*Prueba real con 4 direcciones de la provincia de Girona (clientes ficticios): la ruta elegida es la más rápida y la más corta de las 24 combinaciones posibles.*

### 5. WhatsApp al cliente

Cada propuesta de día y cada parada de la ruta lleva un enlace **"Enviar"** en el Excel. Al hacer clic, WhatsApp se abre con el mensaje ya escrito **en el idioma del cliente**: castellano, catalán, inglés o francés (columna `idioma`; si está vacía, castellano).

Propuesta de día:

> Hola, Sr. Ferrer. Su pedido P-2026019 ya está listo para entregar. ¿Le iría bien recibirlo el viernes 18/12? Responda a este mensaje para confirmarlo o proponernos otro día. Gracias.

> Hello Hotel Mas Roig, your order P-2026027 is ready for delivery. Would Wednesday 16/12 suit you? Please reply to this message to confirm or suggest another day. Thank you.

Aviso el día antes, con la hora estimada de llegada:

> Hola, Família Puig. Li recordem el lliurament de la seva comanda P-2026101 el dilluns 21/12. Arribarem entre les 10:45 i les 12:00. Si hi ha cap problema, respongui aquest missatge. Gràcies.

No necesita ninguna cuenta ni servicio de pago: solo hay que pulsar enviar. Si el cliente no tiene teléfono en la ficha, el enlace abre WhatsApp y se elige el contacto a mano.

### 6. Marcar como entregado

Cuando se entrega un pedido, se escribe **"sí"** (o una "x", o la fecha) en la columna `entregado` de su fila en `entregas.xlsx`. No hay que teclear ningún código: la fila ya existe.

- **Lo ideal: el transportista**, desde el móvil, si `entregas.xlsx` está en una carpeta compartida (Google Drive, OneDrive).
- **Si no: la tienda**, al final del día.

Un pedido entregado pasa a **ENTREGADO** y ya no aparece en alertas, propuestas ni rutas. Si una entrega con fecha pasada no está marcada, sale la alerta **"Entrega sin confirmar"**: o se olvidó marcarla, o la entrega no se hizo y hay que volver a programarla.

### Informe Excel

Una hoja por apartado: Resumen, Alertas, Pedidos, Líneas y, si se piden, **Ruta** y **Propuestas**, con colores por estado y prioridad.

## Programa para Windows (sin instalar Python)

Para la tienda hay un programa con ventana: **Conciliador.exe**. Lo fabrica GitHub automáticamente a partir de este código, con su propio Windows, y se descarga ya hecho.

1. Descargar `Conciliador-Windows.zip` de la última versión en [Releases](https://github.com/didacgibert/conciliador-pedidos/releases).
2. Botón derecho → **Extraer todo**, y mover la carpeta `Conciliador` a Documentos.
3. Abrir `Conciliador.exe`. La primera vez Windows puede avisar («Windows protegió su PC») porque el programa no está firmado: **Más información → Ejecutar de todas formas**.
4. En **Configuración**:
   - Elegir la carpeta de los Excel (la carpeta compartida). Si aún no existen, **Crear plantillas Excel** crea los cinco ficheros con sus columnas y una fila de ejemplo.
   - Opcional: el correo que recibirá el resumen. Con Gmail hace falta una **contraseña de aplicación**, no la contraseña normal.
   - Marcar **Abrir el programa al encender el ordenador** y pulsar **Crear icono en el escritorio**.

Cada vez que se abre, el programa revisa los pedidos, enseña el resumen del día y guarda el informe en la subcarpeta `Informes`. **Abrir informe** lo abre en Excel. El correo sale solo la primera vez del día, aunque se pulse **Revisar pedidos de hoy** varias veces.

La configuración se guarda en `%APPDATA%\ConciliadorPedidos`, fuera de la carpeta del programa: al actualizar a una versión nueva no se pierde.

## Uso con Python

Para desarrollar o usarlo desde la terminal. Requiere Python 3.10 o superior.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Datos de ejemplo (ficticios)
python scripts/generar_datos_ejemplo.py
```

### Conciliación

```bash
python -m conciliador \
  --pedidos datos_ejemplo/pedidos.xlsx \
  --llegadas datos_ejemplo/llegadas.xlsx \
  --entregas datos_ejemplo/entregas.xlsx \
  --hoy 2026-12-15 \
  --salida informe_conciliacion.xlsx
```

```
Pedidos analizados     30
Listos para entregar   20
Parciales              3
Pendientes             6
Entregados             1
Alertas                10

Alertas de prioridad alta:
  · P-2026004: Entrega vencida sin material. Entrega prevista el 14/12/2026 y faltan 3 unidades.
  · P-2026012: Listo sin entrega programada. Todo el material ha llegado y el pedido no tiene fecha de entrega.
  ...
```

### Propuesta de día

Se añaden las opciones al mismo comando (necesitan conexión a internet la primera vez; después usan la caché):

```bash
python -m conciliador \
  --pedidos datos_ejemplo/pedidos.xlsx \
  --llegadas datos_ejemplo/llegadas.xlsx \
  --entregas datos_ejemplo/entregas.xlsx \
  --hoy 2026-12-15 \
  --clientes datos_ejemplo/clientes.xlsx \
  --montaje datos_ejemplo/montaje.xlsx \
  --proponer
```

```
Propuesta de día para pedidos listos sin fecha:
  Hotel Mas Roig         miércoles 16/12    +186 min, +79.2 km  (P-2026027)
  Família Costa          viernes 18/12      +120 min, +0.0 km  (P-2026023)
  Sr. Ferrer             viernes 18/12      +145 min, +10.0 km  (P-2026019)
  Família Puig           Ha pagado 1 viaje: espera a P-2026003, P-2026004  (P-2026012)
```

Sr. Ferrer (Blanes) se propone el mismo día que Família Costa (Lloret de Mar), que ya tenía entrega: añadirlo solo cuesta 10 km. Família Puig no se propone porque ha pagado un solo viaje y aún le faltan pedidos.

### Ruta del día

Con `--ruta --dia-reparto AAAA-MM-DD`. Esta es la salida de la prueba real con 4 direcciones de la provincia de Girona (clientes ficticios), la misma de la captura de arriba:

```
Ruta de reparto:
  1.0   Girona                 sale 08:00                    0.0 km
  1.1   Sr. Ferrer             llega 08:42 · sale 09:07     41.3 km
  1.2   Hotel Mas Roig         llega 10:06 · sale 10:31     63.2 km
  1.3   Família Puig           llega 11:28 · sale 11:53     54.2 km
  1.4   Sra. Vidal             llega 12:39 · sale 13:04     46.4 km
  1.5   Girona                 llega 13:57                  55.7 km
  Día de reparto         21/12/2026
  Paradas en ruta        4
  Km totales             260.8
  Tiempo total           5 h 57 min
  Clientes que no caben  0
  Método                 Óptimo exacto
```

Blanes → Palafrugell → Figueres → Olot es la más rápida de las 24 órdenes posibles (lo comprueba un test con estas mismas direcciones) y también la más corta en kilómetros.

| Opción | Qué hace | Por defecto |
| --- | --- | --- |
| `--proponer` | Propone día para los pedidos listos sin fecha | — |
| `--dias-propuesta` | Días laborables en los que buscar hueco | 10 |
| `--ruta` | Planifica la ruta de un día | — |
| `--dia-reparto` | Día de la ruta (AAAA-MM-DD) | el de `--hoy` |
| `--hora-salida` / `--hora-limite` | Jornada de la furgoneta | 08:00 / 18:00 |
| `--furgonetas` | Número de furgonetas | 1 |

### Ejecución diaria automática

`python -m conciliador.diario` hace todo el circuito de una vez y está pensado para el ordenador de la tienda:

1. Si ya se ha ejecutado hoy, no hace nada (el ordenador puede reiniciarse varias veces).
2. Lee los Excel de la carpeta compartida.
3. Concilia, propone días y planifica la ruta de hoy.
4. Guarda `informe_AAAA-MM-DD.xlsx` (si el de hoy está abierto en Excel, lo guarda con otro nombre).
5. Envía por correo el resumen con el informe adjunto:

```
Resumen del martes 15/12/2026

Pedidos analizados: 30
Listos para entregar: 20
...
ALERTAS DE PRIORIDAD ALTA
  - P-2026004: Entrega vencida sin material. Entrega prevista el 14/12/2026 y faltan 3 unidades.
  - P-2026012: Listo sin entrega programada. Todo el material ha llegado y el pedido no tiene fecha de entrega.
  ...
RUTA DE HOY: no hay entregas programadas.

PEDIDOS LISTOS SIN FECHA (confirmar con el cliente por WhatsApp)
  - Hotel Mas Roig: proponer el miércoles 16/12
  - Família Costa: proponer el viernes 18/12
  ...
```

Los días con reparto, el apartado RUTA DE HOY lista las paradas en orden con la hora de llegada y salida, como en el ejemplo de la ruta.

Si no hay internet, envía igualmente la conciliación y avisa de que no ha podido calcular la ruta. Si falla el correo, no da el día por hecho y lo vuelve a intentar la próxima vez que se encienda el ordenador. Todo queda registrado en `conciliador.log`, en la carpeta de informes.

#### Instalación con Python en Windows

Es la alternativa al programa con ventana, para quien prefiera la terminal.

1. Instalar Python 3.14 desde [python.org](https://www.python.org/downloads/) marcando **"Add python.exe to PATH"**.
2. Copiar la carpeta del proyecto al ordenador y, dentro de ella, abrir una terminal:
   ```bat
   py -3.14 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
3. Copiar `config.ejemplo.ini` como `config.ini` y rellenar la carpeta compartida, la de informes y el correo. Con Gmail hace falta una **contraseña de aplicación**, no la contraseña normal. `config.ini` no se sube nunca a GitHub.
4. Probar a mano: `.venv\Scripts\python -m conciliador.diario --forzar`.
5. Para que se ejecute al encender el ordenador: pulsar `Win + R`, escribir `shell:startup` y poner en esa carpeta un acceso directo a `scripts\ejecutar_diario.bat`. No hacen falta permisos de administrador.

### Ficheros de entrada

Acepta Excel o CSV con estas columnas:

| Fichero | Columnas |
| --- | --- |
| Pedidos | `pedido`, `cliente`, `producto`, `cantidad` |
| Llegadas | `fecha`, `pedido` (puede ir vacío), `producto`, `cantidad` |
| Entregas | `pedido`, `fecha_entrega` y, opcional, `entregado` ("sí", "x" o la fecha) |
| Clientes | `cliente`, `direccion` y, opcionales, `franja_inicio`, `franja_fin` (HH:MM), `viajes_pagados`, `telefono`, `idioma` (`ca`, `es`, `en`, `fr`) |
| Montaje | `producto`, `minutos_montaje` (por unidad; si un producto no aparece, 0) |

## Tests

```bash
python -m pytest
```

Los tests no necesitan internet: usan respuestas reales de Nominatim y OSRM guardadas en `tests/fixtures/`. Uno de ellos comprueba que la ruta elegida con 4 paradas es la más corta de las 24 combinaciones posibles.

## Estructura

```
conciliador/
  core.py         conciliación y alertas
  envios.py       regla de envío (viajes pagados)
  geo.py          coordenadas (Nominatim) y tiempos por carretera (OSRM), con caché
  rutas.py        ruta del día: óptimo exacto u OR-Tools
  propuestas.py   propuesta de día de entrega
  mensajes.py     textos de WhatsApp en 4 idiomas y enlaces
  informe.py      informe Excel con formato
  diario.py       ejecución diaria automática y correo
  ventana.py      programa con ventana (Windows)
  escritorio.py   lo que hace la ventana: revisar, errores claros, accesos directos
  ajustes.py      configuración del programa con ventana
  plantillas.py   Excel vacíos para empezar
  __main__.py     línea de comandos
scripts/
  generar_datos_ejemplo.py
  conciliador_windows.py    punto de entrada de Conciliador.exe
  ejecutar_diario.bat       lanzador para la carpeta Inicio de Windows
config.ejemplo.ini          plantilla de configuración
tests/
.github/workflows/
  tests.yml       tests en Linux y Windows en cada cambio
  windows.yml     fabrica y publica Conciliador.exe
```

## Próximos pasos

- Aviso al cliente si su entrega se retrasa porque falta material.
- Página web para que el transportista marque las entregas desde el móvil.
- Lectura directa desde el ERP o una hoja compartida en lugar de ficheros.

---
Dídac Gibert · [didacgibert.com](https://didacgibert.com)
