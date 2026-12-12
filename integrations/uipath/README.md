# UiPath ↔ Lumora

Se reutiliza la integración **UIPATH** del motor de Automatización de Lumora: obtiene un token OAuth de aplicación externa y llama a `StartJobs`. No hay otro motor, ni una segunda cola de trabajos en LumoraTools.

## Lumora inicia un robot

1. En UiPath crea una aplicación externa confidencial, concede los scopes de aplicación `OR.Jobs` y `OR.Execution` y acceso a la carpeta/proceso correspondiente. Revisa los requisitos de licenciamiento/robot de tu tenant.
2. En Automatización de Lumora crea una conexión UiPath: URL de Orchestrator, Identity URL, Client ID, Client Secret, Folder ID y Release Key del proceso publicado. Los secretos quedan en el almacén de conexiones de Lumora.
3. Crea un flujo por evento, horario o ejecución manual con acción **UIPATH**. Sus argumentos deben coincidir con los argumentos `in_...` que espera el proceso publicado. Simula antes de habilitarlo.

## El robot devuelve su resultado

En el entorno del robot configura `LUMORA_API_URL` (terminada en `/api/`) y `LUMORA_AUTOMATION_TOKEN`; preferiblemente inyéctalos desde Assets de credenciales/secretos de Orchestrator. No los escribas en los argumentos de procesos, XAML ni logs.

En un proceso UiPath, guarda el resultado JSON en un archivo de trabajo y ejecuta Python con **Start Process** (o el paquete de Python de UiPath), usando como directorio de trabajo esta carpeta `integrations`:

```powershell
python -m lumora_integrations send --input resultado.json --key robot-result --execution-key expediente-123-revision-2 --send
```

Usa una clave estable por trabajo/revisión y conserva el almacén de recibos entre ejecuciones. Sin `--send` no se realiza el POST. La salida es JSON; código 1 indica un error que requiere revisión, sin reintento automático. En Lumora crea un flujo **INBOUND** `robot-result`; el resultado se encuentra en `inbound.data`, y este puede crear actividades con el motor existente. Un 202 no garantiza que todas las acciones del flujo hayan tenido éxito: comprueba `runs[].status`.

## Consultar el estado de un job

El comando de consulta usa un perfil de aplicación externa de UiPath configurado por el operador, separado de los tokens de Lumora:

- `UIPATH_IDENTITY_URL`, por ejemplo `https://cloud.uipath.com/identity_`.
- `UIPATH_ORCHESTRATOR_URL`, la URL de tu organización/tenant terminada en `/orchestrator_`.
- `UIPATH_CLIENT_ID`, `UIPATH_CLIENT_SECRET`, `UIPATH_FOLDER_ID`.

```powershell
python -m lumora_integrations uipath-job 12345
```

Solicita `OR.Jobs` y devuelve únicamente ID, estado e inicio/fin. No inicia otro trabajo ni vuelca logs o tokens. La ejecución en Studio/Orchestrator queda pendiente de la prueba con tu tenant.
