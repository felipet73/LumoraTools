# Conectores de negocio de Lumora

Implementación inicial para **Power BI, UiPath, Power Automate, n8n y extracción web**. Python 3.11+; el puente y la CLI no requieren dependencias externas. Se reutilizan las conexiones y flujos del motor de Automatización de Lumora. No se exportan sesiones del navegador ni se conecta Power BI directamente a PostgreSQL.

| Integración | Implementación | Alcance inicial |
| --- | --- | --- |
| Power BI | `powerbi/Lumora.pq`, paquete `Lumora.mez` y generador PBIP/PBIR | Eventos operativos, reporte automático con total, evolución, aplicaciones, tabla y filtros de fecha/aplicación |
| UiPath | Conexión UIPATH existente + CLI de resultado/consulta de job | Lumora inicia procesos, el robot devuelve resultados a un flujo INBOUND |
| Power Automate | Custom connector Swagger 2.0 importable | Ejecutar un flujo INBOUND y consultar los estados devueltos |
| n8n | Workflow JSON importable, desactivado y sin credenciales | Envío manual a INBOUND; se puede conectar a disparadores del usuario |
| Web scraping | Colector HTML configurable | Páginas HTTPS públicas explícitas, selectores simples, robots.txt y salida JSON; envío opcional a Lumora |

## Power BI: del evento al reporte

```text
Lumora Automatización → webhook HMAC por empresa → puente SQLite
                                                   ↓ lectura con clave propia
                                           conector Power Query → reporte Power BI
```

El backend ya emite eventos operativos mediante conexiones con `events`, con este sobre:

```json
{"source":"lumoranet","sentAt":"2026-12-12T10:00:00Z","event":"crm.save","data":{"recordId":"...","version":1,"at":"2026-12-12T09:59:00Z","detail":{},"snapshot":{}}}
```

El puente verifica `X-Lumora-Signature: sha256=<HMAC del cuerpo exacto>`. Cada fuente corresponde a un contexto de Lumora; configura una conexión de ese contexto y **dos secretos diferentes**: firma de entrada y lectura BI. La empresa se determina por la fuente configurada, nunca por un `scopeId` enviado dentro del JSON. No compartas claves entre empresas. El feed de una fuente contiene información de todo su contexto: elige los destinatarios de su clave de lectura con ese alcance.

Configura `LUMORA_BRIDGE_SOURCES` fuera del repositorio, como un arreglo JSON de:

```json
[{"id":"empresa-a","secret":"SECRETO_FIRMA_DE_AL_MENOS_32_CARACTERES","readKey":"CLAVE_LECTURA_DISTINTA_DE_AL_MENOS_32_CARACTERES"}]
```

Los valores del ejemplo son marcadores: genera secretos aleatorios reales, por ejemplo con `python -c "import secrets; print(secrets.token_urlsafe(32))"`. No los incluyas en reportes, scripts o workflows exportados. Cambiar/eliminar una entrada y reiniciar el puente rota/revoca el acceso.

Desde esta carpeta:

```powershell
python -m lumora_integrations bridge --database C:\Lumora\Integraciones\datos\bi.sqlite3
```

Escucha por defecto en `127.0.0.1:8787`. Para un servicio compartido colócalo detrás de un proxy HTTPS con límites de solicitudes, cuerpo y conexiones. Publica solo las rutas del puente, no la base SQLite. Si se ejecuta en contenedor, `--host 0.0.0.0` permite enlazarlo al proxy. Mantén base y copias de seguridad fuera del repositorio, protegidas por permisos del sistema operativo. No es un servidor de Internet independiente.

En **Automatización de Lumora**, configura una conexión Webhook/n8n/Power Automate apuntando a `https://bi.tudominio/webhooks/empresa-a`, con el secreto de firma. Selecciona los eventos de las aplicaciones que se monitorearán, usando los identificadores reales del historial operativo de tu instalación. No uses un cuerpo de regla `rule.action`: esta primera fuente consume el sobre de **reenvío de eventos** mostrado arriba. En desarrollo, una URL local necesita la opción ya existente `AI_ALLOW_LOCAL_WEBHOOKS=true` en Lumora; producción usa HTTPS público.

### Instalar el conector

1. Ejecuta desde la raíz del repo `python scripts/package_integrations.py`.
2. Copia `dist/Lumora.mez` a `Documentos\Power BI Desktop\Custom Connectors`.
3. Es un conector personalizado **no certificado**. En Power BI Desktop habilita la carga de extensiones no certificadas conforme a la política de tu equipo y reinicia Desktop.
4. En **Obtener datos → Lumora BI**, ingresa `https://bi.tudominio/v1/sources/empresa-a/` y guarda la **clave de lectura** en las credenciales de Power BI, sin el prefijo Bearer.
5. El rango por defecto son los últimos 30 días. En Power Query puedes llamar `Lumora.Contents(url, #date(2026,12,1), #date(2026,12,31))` para un rango explícito.

La API devuelve `columns`, `rows`, `nextAfter` y `until`; el conector pagina usando un límite superior fijo para evitar que eventos nuevos prolonguen la carga. Límite: 500.000 filas por actualización; reduce el rango si se alcanza. Los eventos repetidos se deduplican por aplicación, acción, registro, versión y fecha, incluso si cambia el identificador de entrega. La retención inicial es de 180 días, configurable con `--retention-days`. No se guardan actor, contenido, adjuntos, `snapshot` ni `detail` del documento.

### Generar el reporte inicial

Con el conector instalado, ejecuta:

```powershell
python powerbi/generate_dashboard.py --output C:\Lumora\Reportes\Actividad --source-url https://bi.tudominio/v1/sources/empresa-a/
```

Abre `Lumora.pbip` en Power BI Desktop, configura la credencial de esa fuente y actualiza. Genera modelo Import y reporte editable PBIR con tarjeta, barras, línea, tabla y segmentadores; la carpeta de salida debe estar vacía para no sobrescribir un reporte. Puede requerir habilitar PBIP/PBIR en las opciones de tu versión de Desktop. El proyecto se genera sin datos ni claves. La apertura/renderizado en Desktop queda pendiente de prueba; las comprobaciones automáticas validan estructura y referencias, no el motor de Power BI.

La recepción de eventos es continua, pero **Power BI usa actualización Import**, no streaming ni DirectQuery. Para actualizar en Power BI Service configura un gateway compatible con conectores personalizados, el mismo `.mez`, permisos y actualización programada; la frecuencia y publicación dependen de tu licencia/capacidad. No se publica nada automáticamente en Microsoft.

**Datos iniciales:** actividad desde que se activa el reenvío, no historial anterior. Cuenta eventos operativos, no personas únicas ni ventas reales. Los indicadores de ventas, cartera, balances y presupuestos siguen en Analítica de Lumora y requerirán exportaciones BI autorizadas específicas; no se deducen de estos eventos ni se amplían los permisos de los tokens INBOUND para leerlos.

## Automatizaciones y resultados

`POST /api/automation/inbound/{key}` ya existe. En Lumora crea un token de Automatización y una regla INBOUND habilitada para la clave elegida. Su contexto lo determina el token.

Configura en el entorno del proceso `LUMORA_API_URL=https://tu-backend/api/` y `LUMORA_AUTOMATION_TOKEN=lmn_...`. HTTP se permite solo en loopback. Los perfiles alternativos usan `<PERFIL>_API_URL` y `<PERFIL>_AUTOMATION_TOKEN`.

```powershell
python -m lumora_integrations send --input examples/robot-result.json --key robot-result --execution-key job-12345-revision-1
# Tras revisar el resultado, añade --send para realizar el POST.
```

La CLI no sigue redirecciones ni reintenta POST. Conserva recibos por usuario en `~/.lumora/integration-receipts.sqlite3`; `--receipts` permite elegir una ruta persistente compartida por las ejecuciones del robot. Un fallo incierto bloquea el reenvío con esa clave: revisa el historial en Lumora. Esto es deduplicación **local**, no idempotencia global del servidor; `_lumoraTools.executionKey` sirve para correlación. Un 202 puede contener `FAILED`: revisa `runs[].status`.

### Power Automate

Importa `powerautomate/connector.swagger.json` como conector personalizado. Antes ajusta `host` y `basePath` a tu Backend HTTPS. Al crear la conexión, ingresa `Bearer lmn_...` en **Authorization**. Añade la acción `RunInboundFlow`, su clave INBOUND y datos. Desactiva la política de reintentos de la acción y evita ejecutar dos veces un mismo resultado; el conector directo no usa los recibos locales de la CLI. Para llamadas desde Lumora a Power Automate, se reutiliza su conexión Webhook con la URL de un flujo HTTP receptor y validación del HMAC sobre el cuerpo original. La importación del Swagger no crea ese flujo receptor ni lo publica. Los conectores personalizados/HTTP pueden requerir licencia Premium.

### n8n

Importa `n8n/send-to-lumora.json`. Configura la URL en el nodo de envío y crea una credencial **Header Auth** con nombre `Authorization` y valor `Bearer lmn_...`; selecciónala en el nodo HTTP. El archivo no incluye credenciales y está desactivado. Cambia `revision-001` por una clave del proceso y revisa `body.runs` tras el envío. El HTTP Request no sigue redirecciones ni reintenta; no actives reintentos o ejecuciones duplicadas sin controles propios. Como en Power Automate, esta ruta directa no garantiza deduplicación. Para recibir webhooks de Lumora, crea un flujo Webhook que valide HMAC del cuerpo original antes de ejecutar acciones; el workflow incluido cubre el sentido n8n → Lumora.

### UiPath

Consulta [configuración de Orchestrator, resultados del robot y consulta de jobs](uipath/README.md).

## Extracción web

Adapta `examples/web-collector.json`: orígenes HTTPS exactos permitidos, hasta 20 URLs explícitas, selector de filas y campos. Admite `tag`, `.clase`, `#id`, `tag.clase` y descendientes. No admite selectores CSS complejos. Conserva valores como texto; un precio extraído no se convierte automáticamente en importe/moneda.

```powershell
python -m lumora_integrations scrape --config examples/web-collector.json --output recopilado.json
```

Respeta robots.txt (falla cerrado si no puede consultarlo; un 404 permite continuar), intervalos de al menos un segundo y hasta 1.000 filas. Comprueba las IP resueltas y fija la conexión a una dirección pública validada para impedir acceso a servicios locales. No utiliza cookies, login, JavaScript, evasión de CAPTCHA ni crawling ilimitado. Las redirecciones de páginas requieren corregir explícitamente la URL para volver a comprobar robots. El uso debe ajustarse a las condiciones de la fuente y a los datos que estés autorizado a recopilar.

Para entregar los resultados a un flujo INBOUND agrega `--send --key web-import --execution-key fuente-revision-lote`. La salida local sigue disponible. Hasta 63 KB por envío: divide colecciones grandes en lotes; no se truncan silenciosamente.

## Verificación

```powershell
python -m unittest discover -s tests -p "test_integrations*.py" -v
python scripts/package_integrations.py
```

Las pruebas locales usan HTTP loopback y respuestas sintéticas: firma real, aislamiento, deduplicación, paginación, payloads, robots, transporte y archivos generados. La importación/ejecución en Power BI, UiPath, Power Automate y n8n, y las conexiones a datos reales, quedan para la siguiente etapa solicitada.
