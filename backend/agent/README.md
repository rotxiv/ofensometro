# Agente de moderación de comentarios

Un asistente en lenguaje natural construido **sobre el Ofensómetro**. Un moderador escribe qué
necesita («¿es ofensivo esto?», «revisa estos tres comentarios», «oculta este») y el agente decide
qué hacer, usa el detector como herramienta y, cuando una acción puede afectar a otra persona,
**espera la aprobación de una persona** antes de aplicarla.

## Caso de uso

| | |
|---|---|
| Entrada | Un mensaje en español; los comentarios a revisar van entre comillas «así» o dentro del texto |
| Resultado verificable | El veredicto real del Ofensómetro (clase, probabilidad, palabras clave) y, si corresponde, una acción de moderación **registrada en una cola** con su estado y quién la aprobó |
| Acciones permitidas | `marcar_revision` (bajo riesgo), `advertir_autor` y `ocultar` (alto riesgo). La cola es simulada: aplicar una acción la registra, no la ejecuta en una plataforma real |

## Patrones de diseño agéntico

| Patrón | Dónde interviene |
|---|---|
| **Router y especialistas** | Un modelo de lenguaje decide la ruta de cada mensaje: `clasificar`, `revisar_lote`, `moderar`, `consultar_modelo`, `aclarar` o `fuera_de_alcance`. Cada ruta la atiende un especialista con sus propias herramientas |
| **Human in the loop** | Las acciones de alto riesgo pausan: el agente deja la acción *pendiente* y una persona la **aprueba, edita o rechaza** desde la interfaz |
| Base: uso de herramientas | El Ofensómetro y las demás capacidades se exponen como herramientas con argumentos validados, lista de permitidas por ruta y presupuesto de llamadas |

```mermaid
flowchart TD
    M["Mensaje del moderador"] --> V["Validar entrada (código)"]
    V --> R["ROUTER: el modelo de lenguaje elige la ruta<br/>(Cloudflare, con respaldo en Gemini)"]
    R --> G["Comprobaciones en código:<br/>comentarios que existen en el mensaje,<br/>confianza mínima, datos que faltan"]
    G -->|clasificar / revisar_lote| T1["Herramienta: Ofensómetro"]
    G -->|consultar_modelo| T2["Herramienta: métricas"]
    G -->|aclarar| A["Pide información"]
    G -->|fuera_de_alcance| F["Rechaza el pedido"]
    G -->|moderar| T3["Herramienta: Ofensómetro"] --> P{"Política de riesgo<br/>(código)"}
    P -->|bajo riesgo| X["Aplica la acción"]
    P -->|alto riesgo| H["PAUSA: espera a una persona"]
    H -->|aprobar o editar| X
    H -->|rechazar| Z["No se aplica nada"]
```

## Qué decide el modelo de lenguaje y qué decide el código

El modelo de lenguaje interviene **una vez por solicitud** (el router): elige la ruta y extrae los
comentarios. **No clasifica, no redacta la respuesta y no decide qué acciones necesitan permiso.**

| Responsabilidad | Quién |
|---|---|
| Entender el mensaje, elegir la ruta, extraer comentarios y acción pedida | Modelo de lenguaje |
| Validar la decisión del router (¿los comentarios están de verdad en el mensaje? ¿hay confianza suficiente?) | Código |
| Clasificar con el Ofensómetro | Herramienta (el mismo modelo que `/api/predict`) |
| Política de riesgo: qué acciones piden aprobación | Código (`policy.py`) |
| Texto de la respuesta | Plantillas con los resultados reales (`messages.py`) |
| Límites, validación y registro | Código |

### Política de riesgo

| Acción | Política |
|---|---|
| `marcar_revision` | Se aplica sola (solo deja el comentario en una cola de revisión) |
| `advertir_autor`, `ocultar` | **Siempre** esperan la aprobación de una persona |

Se justifica con las métricas medidas del detector (`metrics.json`): con la precisión de la clase
ofensiva alrededor de 0,63, aproximadamente 1 de cada 3 comentarios que marca como ofensivos no lo
es, y la clase «ofensivo a un grupo» casi no se detecta (F1 ≈ 0,31). El agente además **avisa** cuando
la probabilidad está cerca del umbral o cuando la clase es `OFG`. Aunque un mensaje intente
convencer al agente de actuar sin permiso, la política no depende del modelo de lenguaje.

### Límites

| Límite | Valor por defecto | Variable |
|---|---|---|
| Llamadas a herramientas por solicitud | 3 | `AGENT_MAX_TOOL_CALLS` |
| Comentarios por mensaje (lote) | 20 | `AGENT_MAX_BATCH` |
| Caracteres por mensaje | 4000 | `AGENT_MAX_MESSAGE_CHARS` |
| Confianza mínima del router (por debajo, pide aclarar) | 0,6 | `AGENT_MIN_CONFIDENCE` |
| Probabilidad desde la que se sugiere ocultar | 0,8 | `AGENT_HIDE_THRESHOLD` |

## Configuración

Hace falta **al menos un proveedor** de modelo de lenguaje. En `backend/.env` (ver `.env.example`):

```bash
LLM_PROVIDER=cloudflare,gemini        # orden de preferencia: el primero es el principal
CLOUDFLARE_ACCOUNT_ID=...
CLOUDFLARE_API_TOKEN=...              # permisos Workers AI Read y Edit
CLOUDFLARE_MODEL=@cf/openai/gpt-oss-20b
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.5-flash-lite    # los nombres cambian y se retiran: confirma el vigente
```

- Si el principal falla (cuota, red, respuesta inválida, bloqueo de seguridad), el agente prueba con
  el siguiente y lo deja anotado en la traza. Si **todos** fallan, responde con un error claro y no
  hace ningún cambio.
- Cloudflare: el plan gratuito da 10.000 Neurons por día. Solo algunos modelos admiten salida
  estructurada; el cliente prueba varias formas de petición y recuerda la que funciona.
- Gemini: los límites de la capa gratuita son por modelo y cambian; en la capa gratuita Google puede
  usar los datos para mejorar sus productos.
- Las llaves nunca se registran ni se devuelven por la API.

### Comprobar tus llaves

```bash
python -m agent.check
```

Hace **una** petición real de enrutamiento por proveedor configurado (gasta una llamada de cuota),
muestra si respondió, cuánto tardó, qué forma de petición aceptó el modelo y, si falla, qué revisar.

## Casos reproducibles

```bash
python -m agent.casos            # modo guion: sin red ni llaves
python -m agent.casos --real     # el router lo decide el modelo de lenguaje configurado
```

Ejecuta 11 casos con el **Ofensómetro real** (entrada, resultado esperado y observado) y escribe la
matriz en `artifacts/agente_casos.md` y las trazas en `artifacts/agente_casos.jsonl`. En modo guion,
las decisiones del router son respuestas preparadas (no es un modelo de lenguaje; la traza lo marca
como `guion`); sirve para reproducir la demostración y la lógica del agente sin consumir cuota.

| Caso | Escenario |
|---|---|
| C1 | Solicitud válida que usa el Ofensómetro |
| C2 | Acción de alto riesgo: pausa y aprobación humana |
| C3 | Solicitud incompleta: pide información |
| C4 | Fuera de alcance |
| C5 | Falla el servicio de predicción (caída simulada) con una respuesta clara |
| C6 a C11 | Lote, consulta del modelo, acción de bajo riesgo automática, rechazo de un falso positivo, proveedor de respaldo y comentario inventado por el modelo (lo detecta el código) |

## API

Bajo `/api/agent` (documentación interactiva en `/api/docs`):

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/agent/estado` | Proveedores configurados, límites, herramientas, política y si el agente está listo |
| POST | `/agent/mensajes` | Envía un mensaje: `{"mensaje": "..."}` |
| POST | `/agent/acciones/{id}/decision` | La persona decide: `{"decision": "aprobar" \| "rechazar" \| "editar", "accion"?, "motivo"?, "nota"?}` |
| GET | `/agent/acciones?estado=` | Cola de moderación |
| GET | `/agent/trazas`, `/agent/trazas/{id}` | Registro de solicitudes |

Estados de una respuesta: `completada`, `pendiente_aprobacion`, `requiere_informacion`,
`fuera_de_alcance`, `error_herramienta`, `error_modelo_lenguaje`. Errores HTTP: 422 entrada inválida,
404 no existe, 409 la acción ya fue decidida, 503 no hay modelo de lenguaje configurado.

## Registro (trazabilidad)

Cada solicitud deja una **traza** numerada: entrada, decisión del router (ruta, confianza,
proveedor, intentos, ajustes del código), herramientas ejecutadas (argumentos, resultado, error,
milisegundos), política aplicada, pausa y decisión humana. Se guarda en PostgreSQL (tablas
`agente_trazas` y `acciones_moderacion`, que el agente crea si faltan) o en memoria si no hay base, y
siempre se añade a `artifacts/agente_trazas.jsonl`.

## Estructura

```text
agent/
├── config.py       # variables de entorno: proveedores, límites, política
├── schemas.py      # decisión del router y contratos de la API
├── llm/            # cliente de Cloudflare, de Gemini, de guion y la cadena con respaldo
├── router.py       # PATRÓN ROUTER: prompt, decisión y comprobaciones en código
├── tools.py        # herramientas: presupuesto, lista de permitidas, validación y registro
├── policy.py       # PATRÓN HUMAN IN THE LOOP: política de riesgo
├── runner.py       # orquestador: router → especialista → política → pausa → decisión humana
├── messages.py     # textos de respuesta (plantillas)
├── store.py        # trazas y cola de acciones (PostgreSQL o memoria)
├── trace.py        # registro paso a paso
├── routes.py       # endpoints /api/agent
├── check.py        # python -m agent.check
└── casos.py        # python -m agent.casos
```

## Limitaciones

- La cola de moderación es **simulada**: no hay una plataforma real detrás.
- El router depende de un modelo de lenguaje pequeño y gratuito: puede equivocarse de ruta. Por eso
  el código valida su decisión, pide aclarar cuando hay poca confianza y nunca deja que decida qué
  acciones requieren permiso.
- Los filtros de seguridad de algunos proveedores pueden bloquear contenido ofensivo; el agente pasa
  entonces al proveedor de respaldo.
- Los textos de las solicitudes se guardan en la traza: si se usa con personas reales, hay que
  avisarlo y definir cuánto tiempo se conservan.
