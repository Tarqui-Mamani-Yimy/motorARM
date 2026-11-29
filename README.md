# motorARM

Agentes de decisión para inventario y compras sobre un ERP (ERPNext). El usuario pregunta en español
natural qué hacer con un artículo ("¿qué hago con el polietileno PE-200?") y recibe una recomendación:
pedir o no, cuánto y cuándo, con la probabilidad de quedarse sin stock y el costo esperado.

Los números salen de un **motor de decisiones determinista** (pronóstico + simulación Monte Carlo), no de
un LLM. El LLM solo entiende la pregunta y redacta la respuesta. Nada se pide automáticamente: el diseño
final son borradores que una persona aprueba.

> **Estado: prototipo funcional con datos de prueba.** El circuito de texto corre de punta a punta con un
> modelo de IA local. Todavía no hay voz, ni conexión real con ERPNext, ni validación con datos reales de
> la empresa. Ver [Qué está hecho y qué no](#qué-está-hecho-y-qué-no).

## Cómo se responde una pregunta

```
texto del usuario
   |
   v
LLM (modelo local)     extrae solo cómo llamó el usuario al artículo
   |
   v
catálogo               el código (coincidencia aproximada) lo convierte en un id de artículo;
                       si hay duda pregunta, si no existe lo dice
   |
   v
ERP                    stock, historial de demanda, plazos de entrega, costos   (hoy: 4 artículos de prueba)
   |
   v
motor de decisiones    pronóstico -> pedidos candidatos -> simulación -> ranking      (servicio HTTP)
   |
   v
LLM (modelo local)     redacta la respuesta en español
   |
   v
guardia de números     todo número de la respuesta debe venir del motor; si no,
                       se usa una plantilla fija en español
   |
   v
respuesta
```

Reglas de diseño (son las que permiten poner un LLM en el circuito sin riesgo):

1. **El LLM nunca elige el id de un artículo y nunca calcula un número.** Extrae texto; el código lo busca.
2. **Todo número de la respuesta debe aparecer en la respuesta del motor** (`guard.py`). Si el modelo
   inventa uno dos veces, o no responde, contesta una plantilla determinista con los números del propio motor.
3. **El motor no sabe nada del ERP ni del LLM.** Recibe datos y devuelve opciones.
4. **Los artículos desconocidos o ambiguos nunca se adivinan.** El asistente pregunta.

## El modelo de IA

Usamos **solo modelos preentrenados; no se entrenó ni se ajustó nada.**

| Dónde | Modelo | Función |
|---|---|---|
| Desarrollo local (el que hemos usado) | **Qwen3 4B Instruct** (`qwen3:4b-instruct`, 2,5 GB) servido con [Ollama](https://ollama.com) | Extrae el artículo de la pregunta (llamada a herramienta) y redacta la respuesta en español |
| Previsto para el despliegue | Claude Sonnet 5.5 en Amazon Bedrock (`us.anthropic.claude-sonnet-5-5`) | Las mismas dos funciones |

El modelo es intercambiable: `ARM_LLM_PROVIDER=ollama` o `bedrock` (por defecto). Ambos implementan la misma
interfaz pequeña (`LLMClient`), así que no cambia nada más al cambiar de uno a otro.

Qué esperar del modelo local:

- Corre en CPU: una respuesta tarda decenas de segundos (dos llamadas al LLM por pregunta). Sirve para probar, no para una conversación fluida.
- Es más débil que Sonnet para entender preguntas coloquiales o con errores de ortografía. Las reglas de seguridad de arriba (coincidencia en código, guardia de números, plantilla de respaldo) hacen que un modelo débil dé una peor *interpretación*, no *números* incorrectos.
- El camino de Bedrock está implementado y probado con simulaciones, pero **nunca se ha ejecutado contra el servicio real**: la cuenta de AWS tiene un problema de facturación (`INVALID_PAYMENT_INSTRUMENT`) que debe resolver el dueño de la cuenta.

## El motor de decisiones

Servicio HTTP sin estado (`engine/`), contrato en [`engine/openapi/v1.yaml`](engine/openapi/v1.yaml).

1. **Pronóstico**: media de las últimas 26 semanas, más una tendencia amortiguada solo cuando la pendiente es estadísticamente real, más estacionalidad anual solo con 2 años o más de historial y un patrón claro.
2. **Pedidos candidatos**: cantidades que cubren de 1 a 8 semanas y pedidos que cubren todo el horizonte; fechas de pedido desde hoy hasta +28 días; limitados por presupuesto, stock máximo, múltiplo de pedido y cantidad mínima.
3. **Simulación**: 1000 futuros aleatorios (demanda gamma, plazos de entrega observados), los mismos futuros para todas las opciones, así las diferencias son reales.
4. **Ranking**: menor costo esperado (pedido + almacenamiento + quiebre de stock; el costo de compra se excluye a propósito), con un **nivel mínimo de servicio** opcional como piso. Devuelve las 3 mejores opciones distintas más la referencia "no pedir".

También informa `warnings` (historial corto, piso no alcanzable, stock máximo bloquea pedidos) y errores
claros (historial insuficiente, restricciones imposibles).

## Qué está hecho y qué no

| Hecho | Notas |
|---|---|
| Motor de decisiones | Pronóstico, opciones, simulación, piso de servicio, contrato v1, API key, límites de tamaño, logs |
| Empaquetado del motor | Dockerfile (usuario sin privilegios, health check), smoke test, [`engine/DEPLOY.md`](engine/DEPLOY.md) |
| Backtesting del pronóstico | Solo con series sintéticas; valida la mecánica, no la demanda real |
| Circuito de texto del orquestador | Extracción del artículo, coincidencia aproximada, guardia de números, plantilla de respaldo |
| Modelo de IA local | Ollama + Qwen3 4B, seleccionable con una variable de entorno |
| Interfaz HTTP | `POST /v1/chat` y una página de chat mínima |
| Conjunto de evaluación | 100 frases en español (directas, coloquiales, con errores, ambiguas, desconocidas, fuera de alcance, intentos de inyección de instrucciones) |
| CI | GitHub Actions: Python 3.11 y 3.13, construye y prueba la imagen del motor |

| Pendiente | Por qué importa |
|---|---|
| **Voz** (entrada y salida hablada) | Previsto: faster-whisper + una voz neutra preentrenada para texto a voz, todo en CPU al principio |
| **ERPNext** | Los datos salen de `FixtureERP` (4 artículos falsos). Falta levantar ERPNext, una app personalizada y un cliente de API |
| **Borradores y registro de auditoría en el ERP** | El asistente recomienda; todavía no crea nada |
| **Validación con datos reales** | Los costos (sobre todo el costo de quedarse sin stock) son inventados; los umbrales se ajustaron con datos sintéticos. Aún no sabemos si las recomendaciones son *buenas*, solo que son coherentes |
| **Ejecución con Sonnet 5.5 en Bedrock** | Bloqueada por el problema de facturación de AWS |
| Varios artículos con presupuesto compartido, varios proveedores, descuentos por volumen, productos perecederos | No están modelados |

## Probarlo en local (sin AWS)

Requisitos: Python 3.11 o superior, [Ollama](https://ollama.com) en ejecución y Docker (solo para la imagen del motor).

```bash
ollama pull qwen3:4b-instruct

cd orchestrator
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,serve]' -e ../engine
ARM_LLM_PROVIDER=ollama .venv/bin/uvicorn arm_orchestrator.server:app --port 8100
```

Abre <http://localhost:8100> y pregunta por uno de los artículos de prueba: `Polietileno PE-200`,
`Polietileno PE-100`, `PP-300`, `Cartón CT-48`. O desde la terminal:

```bash
curl -s localhost:8100/v1/chat -H 'content-type: application/json' \
  -d '{"message":"¿Qué hago con el polietileno PE-200?"}'
```

Ejecutar el motor como servicio aparte (así se verá en producción):

```bash
docker build -t arm-decision-engine engine/
docker run -p 8000:8000 -e ARM_ENGINE_API_KEY=changeme arm-decision-engine
ARM_ENGINE_API_KEY=changeme python engine/scripts/smoke_test.py http://localhost:8000
# luego se apunta el orquestador a él: ARM_ENGINE_URL=http://localhost:8000 ARM_ENGINE_API_KEY=changeme
```

### Configuración (orquestador)

| Variable | Valor por defecto | Significado |
|---|---|---|
| `ARM_LLM_PROVIDER` | `bedrock` | `bedrock` u `ollama` |
| `ARM_LLM_MODEL_ID` | el del proveedor | Perfil de inferencia de Bedrock o nombre del modelo de Ollama |
| `OLLAMA_HOST` | `http://localhost:11434` | Servidor de Ollama |
| `ARM_ENGINE_URL` | sin definir | URL del servicio del motor. Sin definir = el motor corre dentro del mismo proceso (solo desarrollo) |
| `ARM_ENGINE_API_KEY` | sin definir | Se envía al motor en la cabecera `X-API-Key` |

## Pruebas y evaluación

```bash
cd engine && .venv/bin/python -m pytest              # motor (incluye una prueba rápida de backtesting sintético)
cd orchestrator && .venv/bin/python -m pytest        # orquestador (sin conexión; las pruebas reales de Bedrock se omiten)
cd orchestrator && ARM_LLM_PROVIDER=ollama .venv/bin/python eval/run_eval.py full   # 100 frases con el modelo real
cd engine && .venv/bin/python backtest/run_backtest.py                               # backtesting del pronóstico
```

Las frases de evaluación las escribieron las mismas personas que escribieron el buscador de artículos, así
que un puntaje alto en `eval/run_eval.py resolver` no es una medición independiente. Hay que agregar frases
reales de usuarios cuando las tengamos.

## Estructura del repositorio

| Carpeta | Qué es |
|---|---|
| `engine/` | Servicio del motor de decisiones, contrato OpenAPI, Dockerfile, backtesting, guía de despliegue ([`DEPLOY.md`](engine/DEPLOY.md)) |
| `orchestrator/` | Adaptadores de LLM (Ollama, Bedrock), búsqueda en el catálogo, guardia de números, flujo, API HTTP del chat, conjunto de evaluación |
| `.github/workflows/` | CI |

El contrato del motor es lo único que comparten los dos proyectos: las pruebas del orquestador lo leen para
validar las solicitudes que construye.

## Próximos pasos sugeridos

1. **Equipo de despliegue**: poner la imagen del motor detrás de TLS en una red privada (ver `engine/DEPLOY.md`).
2. **ERPNext**: levantarlo, agregar una app personalizada y un usuario de API, y reemplazar `FixtureERP` por un cliente real.
3. **Información del negocio**: definir el costo real de quedarse sin stock, el costo de almacenamiento y los niveles de servicio por clase de artículo; elegir un grupo piloto de artículos.
4. **AWS**: el dueño de la cuenta arregla el método de pago; después se corre la evaluación de las 100 frases con Sonnet 5.5 y se compara con el modelo local.
5. **Voz**: voz a texto y texto a voz, con confirmación hablada del artículo y la cantidad.
6. **Validar**: comparar las recomendaciones del motor con decisiones reales pasadas antes de confiarle compras.

El trabajo se hace en la rama `YIMY` y se fusiona en `main`.
