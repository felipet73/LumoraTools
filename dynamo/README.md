# LumoraDynRvt y LumoraDynCivil

Paquetes C# **Zero-Touch** para Dynamo de **Revit 2027** y **Civil 3D 2027**. Objetivo: .NET 10, Windows x64 y Dynamo 4.0.2 o compatible. No son complementos de cinta ni reemplazan las paletas web existentes de LumoraTools.

## Nodos de esta entrega

| Paquete | Nodo | Resultado |
| --- | --- | --- |
| Ambos | `Session.FromEnvironment` | Referencia un perfil de conexión, sin poner credenciales en el gráfico |
| Ambos | `Data.Table` | JSON de columnas/filas con documento, clave de documento y unidades explícitas |
| Ambos | `Automation.Send` | Envía la tabla o un objeto JSON a una automatización INBOUND existente en Lumora |
| LumoraDynRvt | `RevitDocument.Current` | Título, DocumentKey, versión, unidad de longitud del proyecto y tipo de documento |
| LumoraDynRvt | `Elements.ByCategory` | UniqueIds, nombres y aviso de truncamiento y NextOffset por categoría interna (`OST_Walls`, etc.) |
| LumoraDynRvt | `Parameters.Read` / `ReadBuiltIn` | Parámetro de instancia por nombre: valor, valor interno, texto, tipo y unidad del proyecto |
| LumoraDynCivil | `Drawing.Current` | Nombre, FingerprintGuid como DocumentKey, versión y unidades del dibujo |
| LumoraDynCivil | `Alignments.List` / `Properties` | Handles, nombres, longitudes y PK |
| LumoraDynCivil | `Alignments.PointAtStation` | Coordenadas por PK y desfase usando la API de Civil |
| LumoraDynCivil | `Surfaces.List` / `Properties` | Handles, tipo, áreas, cotas, corte y relleno cuando la API los ofrece |

Los nodos de modelo son de **lectura** y se ejecutan dentro de su aplicación. No dejan DBObjects de Civil vivos después de cerrar una transacción. Los valores no disponibles son `null`, no cero. En Revit, `Value` usa las unidades del proyecto para parámetros medibles; `RawValue` conserva las unidades internas. Un nombre de parámetro duplicado se rechaza, sin elegir uno arbitrariamente. `ReadBuiltIn` evita depender del idioma usando identificadores como `HOST_AREA_COMPUTED` o `HOST_VOLUME_COMPUTED`. Los IDs de tipo ElementId se representan como texto para conservar su precisión.

En Civil, las longitudes/coordenadas usan las unidades del dibujo, las áreas esas unidades al cuadrado y los volúmenes al cubo. **No se presupone que sean metros.** Vincula los UniqueIds de Revit o los handles de Civil con su DocumentKey; no son identificadores globales independientes del documento. Un archivo copiado puede conservar la identidad del modelo de origen.

## Compilar

Necesitas el SDK de .NET 10. Los proyectos usan referencias de compilación fijadas: Dynamo `4.0.2.3870`, Revit API `2027.0.2` y AutoCAD.NET `26.0.0`. Revit usa el paquete de referencias comunitario `Revit_All_Main_Versions_API_x64`; también puedes compilar con las DLL de tu instalación licenciada:

```powershell
dotnet build dynamo/src/LumoraDynRvt -c Release -p:RevitApiDirectory="C:\Program Files\Autodesk\Revit 2027"
dotnet build dynamo/src/LumoraDynCivil -c Release
python scripts/package_dynamo.py
```

O compila y empaqueta con `python scripts/package_dynamo.py --build`. Puedes cambiar la referencia de Dynamo con `-p:DynamoSdkVersion=<versión instalada>` al compilar. No se incluyen RevitAPI, DLL de AutoCAD/Civil, RevitServices, DynamoServices ni ProtoGeometry en los ZIP: las aporta el anfitrión. Civil usa AeccDbMgd por reflexión, como el conector existente; debe estar cargado en Civil 3D.

Salidas: `dist/LumoraDynRvt-0.1.0.zip` y `dist/LumoraDynCivil-0.1.0.zip`.

## Instalar

1. Cierra Dynamo. Descomprime cada ZIP conservando su carpeta `LumoraDynRvt` o `LumoraDynCivil`, en **directorios padre separados por aplicación**. No agregues como ruta de paquetes una carpeta que contenga ambos.
2. En Dynamo de la aplicación correspondiente, agrega la carpeta **padre** en Preferencias → rutas de paquetes, o copia el paquete a su directorio de paquetes de usuario.
3. Instala **LumoraDynRvt solo en Dynamo para Revit** y **LumoraDynCivil solo en Dynamo para Civil 3D**. No son para Dynamo Sandbox ni versiones 2026.
4. Reinicia Dynamo y busca el nombre del paquete en la biblioteca.
5. Abre un proyecto/dibujo. Prueba primero `RevitDocument.Current` o `Drawing.Current` y las lecturas.

Los archivos `examples/*.ds` se copian a un bloque **Código** de Dynamo; no son gráficos `.dyn` validados. Sus envíos llevan `run=false`. El ejemplo Civil requiere al menos un alineamiento. `Elements.ByCategory` informa `Truncated` y `NextOffset`; puedes continuar pasando ese offset hasta obtener `-1`. Lee sin modificar el documento entre páginas y divide la extracción en lotes antes de enviarla.

## Conectar con Lumora

Esta versión usa el endpoint real `POST /api/automation/inbound/:key` y un token de **Automatización**, con prefijo `lmn_`. No utiliza el Client Secret de Autodesk ni las cookies de las paletas web. El token determina el contexto autorizado; los campos de documento/proyecto del payload son datos y no otorgan permisos.

En Lumora, crea y habilita un flujo con disparador **INBOUND**, por ejemplo `dynamo-revit` o `dynamo-civil`, y configura sus acciones. Este paquete no inventa endpoints para leer clientes, crear partidas o subir archivos directamente: esas acciones deben estar implementadas y configuradas en el flujo. Una aceptación no significa que todas sus acciones hayan terminado correctamente; revisa `ResponseJson` y el historial de Automatización.

Configura estas variables **fuera del gráfico**, en el entorno del proceso que iniciará Revit o Civil 3D:

```powershell
$env:LUMORA_API_URL = 'http://127.0.0.1:3001/api/'
$secret = Read-Host 'Token de Automatización de Lumora' -AsSecureString
$env:LUMORA_AUTOMATION_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
# Inicia después Revit/Civil 3D desde este entorno para que herede las variables.
```

Para producción usa HTTPS. HTTP solo se acepta en loopback. No pongas el token en un bloque Código, nodo String, ejemplo o repositorio. `Session.FromEnvironment("EMPRESA_A")` usa `EMPRESA_A_API_URL` y `EMPRESA_A_AUTOMATION_TOKEN`. La URL tampoco se elige en el gráfico: pertenece al perfil del operador para evitar enviar credenciales a una dirección incrustada en un gráfico recibido.

### Envío deliberado y duplicados

- Usa Dynamo en **modo Manual**. Prepara y revisa el JSON con `run=false`.
- Cambia a `run=true` solo para la ejecución deseada y proporciona una `executionKey` propia, por ejemplo `obra-a-mediciones-revision-003-lote-01`.
- No generes la clave con una hora cambiante o un GUID nuevo en cada evaluación automática.
- La misma conexión/flujo/clave y contenido no se vuelve a enviar: devuelve `AlreadySent` incluso al reiniciar el anfitrión. Cambiar contenido o credenciales con una clave ya usada exige revisión y una nueva clave deliberada.
- Los recibos se guardan por usuario en `%LOCALAPPDATA%\Lumora\Dynamo\receipts`, sin tokens ni datos del modelo. Incluyen huellas, identificadores y estados de ejecución.
- Si hay timeout, corte de red o respuesta inesperada, **no hay reintento automático**. La respuesta pudo haberse procesado: revisa el historial de Lumora antes de decidir una nueva clave. No borres los recibos para forzar reenvíos.
- Es deduplicación local, no una garantía de ejecución única del servidor entre distintos equipos. `_lumoraDynamo.executionKey` llega al flujo para añadir controles de idempotencia del lado servidor cuando se necesiten.

El cuerpo contiene la tabla y `_lumoraDynamo` con paquete, versión de esquema y clave de ejecución. En un flujo de Lumora, las columnas se encuentran en `inbound.data.table.columns` y las filas en `inbound.data.table.rows`. Se limita el JSON a menos de 64 KB, conforme al endpoint. Los enteros mayores que el rango exacto de JavaScript deben enviarse como texto. Para datos mayores usa lotes pequeños con claves distintas; los modelos se siguen administrando por Archivos y las paletas web.

## Verificación y límites

```powershell
dotnet test dynamo/tests/Lumora.Dynamo.Tests -c Release
python -m unittest discover -s tests -p test_dynamo_packages.py -v
```

CI compila contra las referencias 2027 y prueba transporte, validación, recibos y ZIP. **No ejecuta Revit, Civil 3D ni sus sesiones Dynamo**. Antes de distribuir ampliamente, verifica en cada instalación 2027: carga del paquete sin DLL duplicadas, documento activo, unidades, UniqueIds/handles, propiedades, coordenadas por PK, y un flujo INBOUND de prueba con una cuenta autorizada. La edición de modelos, las transacciones de escritura, consulta directa de otras APIs de Lumora y los nodos especializados adicionales quedan para siguientes entregas.


### Errores habituales

| Código | Acción |
| --- | --- |
| `INVALID_API_URL` | Configura la URL del Backend terminada en `/api/`, no la del panel web. Usa HTTPS salvo loopback. |
| `AUTOMATION_TOKEN_REQUIRED` | Revisa el perfil del entorno e inicia el anfitrión desde el proceso que tiene el token. |
| `EXECUTION_KEY_CONFLICT` | El contenido cambió con una clave ya usada. Revisa la revisión/lote antes de elegir otra. |
| `CONNECTION_SCOPE_CHANGED` | Cambiaron las credenciales del perfil. Comprueba el contexto antes de continuar. |
| `PREVIOUS_OUTCOME_REQUIRES_REVIEW` / `OUTCOME_UNKNOWN_REVIEW_LUMORA` | Revisa el historial de Automatización: la operación pudo haberse ejecutado. |
| `PAYLOAD_TOO_LARGE` / `BATCH_TOO_LARGE` | Divide la tabla en lotes pequeños, cada uno con su clave deliberada. |
| `LARGE_NUMBER_REQUIRES_TEXT` | Representa el identificador/número grande como texto para evitar pérdida de precisión en JSON. |
| `AMBIGUOUS_PARAMETER_NAME` | Usa `ReadBuiltIn` o un nombre que identifique un solo parámetro de instancia. |
| `NO_REVIT_DOCUMENT` / `CIVIL_UNAVAILABLE` | Ejecuta Dynamo dentro del producto correspondiente y abre un documento. |
