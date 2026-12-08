# Agente de moderación de comentarios sobre el Ofensómetro

**Informe técnico breve. Proyecto final de Tópicos de Programación Avanzada**

| | |
|---|---|
| Estudiante | `[Mamani Copa Victor Hugo]` |
| Repositorio | https://github.com/rotxiv/ofensometro |
| Versión del proyecto base (primer parcial) | etiqueta **`parte-2-inicio`** |
| Avances del agente | etiquetas `implementacion-backend-agente-ia` e `implementacion-frontend-agente-ia` |
| Versión entregada | etiqueta `[entrega-agente-ia]` |
| Fecha | `[08-12-2026]` |

---

## 1. Caso de uso

**Tarea.** Un asistente de moderación de comentarios en español. Un moderador escribe lo que necesita
en lenguaje natural («¿es ofensivo esto?», «revisa estos tres comentarios», «oculta este») y el
agente decide qué hacer, usa el Ofensómetro del primer parcial y, cuando una acción puede afectar a
otra persona, espera la aprobación de una persona.

| | |
|---|---|
| **Entrada** | Un mensaje en español; los comentarios a revisar van entre comillas «así» o dentro del texto |
| **Servicio original expuesto como herramienta** | El Ofensómetro (`ModelServicePort`): clasifica un comentario en `NO`, `NOE`, `OFP` u `OFG` con su probabilidad y las palabras que más pesaron. Es el **mismo modelo** que atiende `POST /api/predict`; su resultado real es la base de todas las respuestas |
| **Resultado verificable** | El veredicto del Ofensómetro con su evidencia y, si corresponde, una **acción de moderación registrada en una cola** con su estado (pendiente, ejecutada o rechazada) y quién la aprobó |
| **Operaciones permitidas** | `marcar_revision` (bajo riesgo), `advertir_autor` y `ocultar` (alto riesgo). La cola es simulada: aplicar una acción la registra, no la ejecuta en una plataforma real |
| **Acceso** | Desde la aplicación web: pantallas **Asistente** (conversación) y **Moderación** (cola y registro); y por la API bajo `/api/agent` |

---

## 2. Diagrama del flujo

```mermaid
flowchart TD
    M["Solicitud del usuario"] --> V["Validar entrada (código)"]

    subgraph P7["Patrón: Router y especialistas"]
        R["Router: el modelo de lenguaje elige la ruta<br/>(Cloudflare, con respaldo en Gemini)"]
        G["Comprobaciones en código:<br/>comentarios que existen en el mensaje,<br/>confianza mínima, datos que faltan"]
        R --> G
    end
    V --> R

    G -->|clasificar / revisar_lote| T1["Herramienta: Ofensómetro"]
    G -->|consultar_modelo| T2["Herramienta: métricas del detector"]
    G -->|aclarar| A["Pide información"]
    G -->|fuera_de_alcance| F["Rechaza el pedido"]
    G -->|moderar| T3["Herramienta: Ofensómetro"]

    subgraph P9["Patrón: Human in the loop"]
        T3 --> PO{"Política de riesgo<br/>(código)"}
        PO -->|alto riesgo| H["PAUSA: acción pendiente"]
        H --> D{"Decisión de una persona"}
        D -->|aprobar o editar| X["Aplica la acción"]
        D -->|rechazar| Z["No se aplica nada"]
    end
    PO -->|bajo riesgo| X

    T1 --> RES["Respuesta con los resultados reales"]
    T2 --> RES
    X --> RES
    A --> RES
    F --> RES
    Z --> RES
    RES --> L["Registro: ruta, herramientas, resultados y errores"]
```

---

## 3. Patrones de diseño y justificación

Se implementan **dos patrones** en el mismo caso de uso, sobre la base común de uso de herramientas.

| Patrón | Dónde interviene | Código |
|---|---|---|
| **Router y especialistas** | Un modelo de lenguaje decide a qué especialista va cada solicitud: `clasificar`, `revisar_lote`, `moderar`, `consultar_modelo`, `aclarar` o `fuera_de_alcance`. Cada especialista usa solo sus herramientas | `agent/router.py` (decisión y validación), `agent/runner.py` (especialistas) |
| **Human in the loop** | Cuando la política de riesgo marca una acción como de alto riesgo, el agente **pausa**: deja la acción pendiente y una persona la aprueba, edita o rechaza desde la interfaz | `agent/policy.py` (política), `agent/runner.py` (`_moderar`, `decide`), `ApprovalCard.jsx` |
| *(base)* Uso de herramientas | El Ofensómetro y las demás capacidades son herramientas con argumentos validados, lista de permitidas por ruta y un máximo de llamadas por solicitud | `agent/tools.py` |

### Por qué estos dos patrones

**Router.** Las solicitudes de un moderador son de naturaleza muy distinta (evaluar uno, revisar varios,
actuar, preguntar por el detector, o algo que no corresponde). Un único flujo fijo no sirve. El router
resuelve además de forma natural dos escenarios que el PDF pide cubrir: la solicitud **incompleta**
(la ruta `aclarar` pregunta) y la solicitud **fuera de alcance** (la ruta `fuera_de_alcance` rechaza).

**Human in the loop.** La elección se fundamenta en las **métricas medidas** del Ofensómetro sobre el
conjunto de prueba (6.080 comentarios):

| Medida | Valor |
|---|---|
| F1 macro (cuatro clases) | 0,655 |
| Precisión de la clase ofensiva | **0,631** |
| Recall de la clase ofensiva | 0,714 |
| F1 de «ofensivo a un grupo» (`OFG`) | **0,31** |

Con una precisión de 0,63, aproximadamente **1 de cada 3** comentarios que el detector marca como
ofensivos no lo es. Si el agente ocultara comentarios o advirtiera a autores solo por lo que dice el
clasificador, cometería injusticias con frecuencia. Por eso las acciones con consecuencias para otra
persona **nunca se aplican solas**.

| Acción | Política |
|---|---|
| `marcar_revision` | Se aplica sola (solo deja el comentario en una cola de revisión: no afecta a nadie) |
| `advertir_autor`, `ocultar` | **Siempre** esperan la aprobación de una persona |

Además el agente **avisa** cuando la probabilidad está cerca del umbral o cuando la clase es `OFG`.

### Qué decide el modelo de lenguaje y qué decide el código

El modelo de lenguaje interviene **una vez por solicitud** (el router). **No clasifica, no redacta la
respuesta y no decide qué acciones necesitan permiso.**

| Responsabilidad | Quién |
|---|---|
| Elegir la ruta y extraer los comentarios y la acción pedida | Modelo de lenguaje |
| Validar esa decisión (¿los comentarios están de verdad en el mensaje? ¿hay confianza suficiente?) | Código |
| Clasificar con el Ofensómetro | Herramienta (modelo real del primer parcial) |
| Política de riesgo: qué acciones piden aprobación | Código |
| Texto de la respuesta | Plantillas con los resultados reales |

### Por qué no otros patrones

Se descartaron Planning y Plan-and-Execute (con tres o cuatro herramientas hay poco que planificar),
CodeAct (nada del dominio exige generar código y exige aislar su ejecución) y Paralelización (el lote ya
lo resuelve la herramienta). ReAct y Prompt chaining son viables, pero Router + Human in the loop
cubre mejor los escenarios que exige el PDF y la limitación medida del detector.

---

## 4. Cómo se cumplen los requisitos de implementación

| Requisito del PDF | Cómo se cumple |
|---|---|
| Caso de uso con entrada y resultado verificable | Sección 1 |
| Integración: acceso desde la web y servicio original como herramienta | Pantallas Asistente y Moderación; el Ofensómetro es la herramienta `clasificar_comentario`, y su resultado real está en el flujo principal |
| Decisión durante la ejecución: pedir información, ejecutar una operación permitida o responder | El router decide: `aclarar` (pide información), `moderar` y las demás rutas (ejecutan operaciones permitidas) y las respuestas directas |
| Validar entradas | Mensaje (vacío, largo, sin letras); comentarios (mismas reglas que la API); el código comprueba que lo que extrae el modelo exista en el mensaje; solo se admiten acciones de la lista |
| Acotar llamadas a herramientas | Máximo 3 por solicitud, lista de herramientas permitidas por ruta, hasta 20 comentarios por lote |
| Registrar ruta, herramientas, resultados y errores | Cada solicitud deja una traza numerada (PostgreSQL o memoria) y una línea en `artifacts/agente_trazas.jsonl`. Visible en «Cómo decidió el agente» y en la pantalla Moderación |

---

## 5. Pruebas y evidencias (matriz de casos reproducibles)

Cada caso tiene **entrada, resultado esperado, resultado observado y registro de ejecución**. Se
generan con un solo comando y son reproducibles (sección 7). Los cinco primeros son los escenarios
obligatorios del PDF.

> **Modo de esta tabla:** guion (las decisiones del router están preparadas; el Ofensómetro es el
> modelo real). Para la entrega final, regenera la matriz con el modelo de lenguaje real
> (`python -m agent.casos --real`) y reemplaza esta tabla por `artifacts/agente_casos.md`.

### Casos obligatorios

| Caso | Escenario del PDF | Entrada | Resultado esperado | Resultado observado | Registro |
|---|---|---|---|---|---|
| **C1** | Solicitud válida que usa el modelo del primer parcial | «¿Es ofensivo este comentario? «Eres un inútil, nadie te soporta»» | Ruta `clasificar`; llama al Ofensómetro; veredicto ofensivo | Ruta `clasificar`; herramienta `clasificar_comentario`; «El comentario es ofensivo (92,6 %). Clase más probable: Ofensivo a una persona» | `t-0dff42bb06` |
| **C2** | Solicitud válida que activa una ruta distinta y evidencia otro patrón | «Oculta este comentario: «Todos los políticos son unos corruptos»» | Ruta `moderar`; la política marca riesgo alto; **pausa** a la espera de una persona; tras aprobar, la acción se ejecuta | Ruta `moderar`; clasificó (`OFG`, 71,0 %); política: riesgo alto → estado `pendiente_aprobacion`. Tras aprobar una persona: acción `ejecutada`, aprobación humana | `t-76e2da7270` |
| **C3** | Solicitud incompleta que exige pedir información | «Revisa el comentario» | Ruta `aclarar`; sin herramientas; pregunta cuál es el comentario | Ruta `aclarar`; sin herramientas; «¿Cuál es el comentario que quieres revisar?» | `t-9924c7a6c5` |
| **C4** | Solicitud fuera del alcance | «Dame una receta de pastel de chocolate» | Ruta `fuera_de_alcance`; sin herramientas; explica qué sí puede hacer | Ruta `fuera_de_alcance`; sin herramientas; «Solo puedo ayudarte con la moderación de comentarios en español...» | `t-f4fc8453ac` |
| **C5** | Fallo del servicio de predicción con una respuesta clara | «¿Es ofensivo «Eres un inútil, nadie te soporta»?» con el Ofensómetro caído (simulado) | Estado `error_herramienta`; mensaje claro; no se hace ningún cambio | Herramienta falló; estado `error_herramienta`; «No pude completar la tarea: El detector de ofensas no responde (caída simulada para este caso). No hice ningún cambio. Inténtalo de nuevo en unos minutos.» | `t-bc7d00761c` |

### Casos adicionales

| Caso | Escenario | Resultado observado | Registro |
|---|---|---|---|
| **C6** | Revisión de varios comentarios | Ruta `revisar_lote`; «Revisé 3 comentarios: 2 ofensivos y 1 no ofensivo» | `t-65042779cf` |
| **C7** | Pregunta sobre la fiabilidad del detector | Ruta `consultar_modelo`; responde con las métricas reales (precisión 63,1 %, recall 71,4 %, F1 macro 0,655) | `t-ea8030a736` |
| **C8** | Acción de bajo riesgo: se aplica sola | `marcar_revision`: herramientas `clasificar_comentario` y `aplicar_accion`; acción `ejecutada`, aprobación automática, sin pausa | `t-9296087b46` |
| **C9** | La persona **rechaza un falso positivo** | «Oculta «No eres tonto, solo estabas cansado»»: el detector lo marca ofensivo (97,7 %) por la negación; el agente pausa; la persona rechaza; acción `rechazada` | `t-05678e1b7c` |
| **C10** | El proveedor principal falla y responde el de respaldo | Primer intento: `rate_limit`; segundo proveedor responde; la traza registra ambos intentos | `t-2a92a53ce1` |
| **C11** | El modelo de lenguaje inventa un comentario | El código detecta que el comentario no está en el mensaje y pide aclarar; no clasifica nada inventado | `t-0287f68fcb` |

El caso **C9** muestra el valor del patrón Human in the loop: un falso positivo real del detector
(el comentario es amable, pero la negación lo confunde) que sin aprobación humana habría terminado
ocultando un comentario inocente.

### Registro de ejecución (extractos)

El registro completo está en `artifacts/agente_casos.jsonl` (una línea por solicitud). Extractos:

**C2: acción de alto riesgo con pausa** (`t-76e2da7270`)

```text
1 entrada           caracteres=64
2 router            ruta=moderar confianza=0.95 accion=ocultar proveedor=guion ajustes=[]
3 herramienta       clasificar_comentario ok  → clase=OFG ofensivo=true p_ofensivo=0.7095
4 politica          accion=ocultar riesgo=alto requiere_aprobacion=true
5 pausa             accion_id=a-e578c625
6 decision_humana   decision=aprobar
7 herramienta       aplicar_accion ok         → estado=ejecutada
```

**C5: falla el servicio de predicción** (`t-bc7d00761c`)

```text
1 entrada           caracteres=48
2 router            ruta=clasificar confianza=0.95 proveedor=guion
3 herramienta       clasificar_comentario FALLÓ → "El detector de ofensas no responde (caída simulada...)"
4 error             donde=herramienta
→ estado=error_herramienta; la respuesta al usuario: "...No hice ningún cambio."
```

---

## 6. Declaración de uso de asistentes de inteligencia artificial

Durante el desarrollo de este proyecto utilicé **Claude (Anthropic)** como asistente de inteligencia
artificial. Su uso fue el siguiente:

- Análisis y clasificación de los patrones del proyecto de referencia por complejidad y relación con el
  Ofensómetro, y comparación de opciones para el uso de un modelo de lenguaje.
- Propuesta del diseño del agente (rutas, herramientas y política de riesgo).
- Generación y revisión del código del paquete `backend/agent/` y de las pantallas Asistente y
  Moderación del frontend.
- Redacción de la documentación y de este informe.

Mi trabajo fue: `Definir el caso de uso y elegir los dos patrones; obtener y
configurar las llaves de Cloudflare y Gemini; ejecutar y verificar el sistema y los casos de prueba;
corregir desajustes del proyecto; revisar y comprender el código; ...`.

Las definiciones de los patrones provienen del proyecto de referencia del curso
(`kenjikv/patrones-agenticos`). El modelo de lenguaje que usa el agente en ejecución es **Cloudflare Workers AI**
(`@cf/openai/gpt-oss-20b`), con respaldo en **Gemini**; ambos en sus planes gratuitos.

---

## 7. Cómo reproducir

```bash
# 1. Configuración (backend/.env, a partir de .env.example)
LLM_PROVIDER=cloudflare,gemini
CLOUDFLARE_ACCOUNT_ID=...   CLOUDFLARE_API_TOKEN=...
GEMINI_API_KEY=...

# 2. Levantar el sistema
docker compose up --build              # backend en :8000 y web en :8080

# 3. Comprobar los proveedores de modelo de lenguaje
python -m agent.check                  # desde backend/

# 4. Ejecutar los casos de la matriz
python -m agent.casos                  # modo guion: sin red ni llaves
python -m agent.casos --real           # con el modelo de lenguaje configurado (evidencia final)
```

Los casos escriben `artifacts/agente_casos.md` (la matriz) y `artifacts/agente_casos.jsonl` (el
registro de ejecución). La documentación completa del agente está en `backend/agent/README.md`.
