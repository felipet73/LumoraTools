# Lumora para Blender

[Reanudar un envío o una recepción de Revit](../docs/sincronizacion-revit.md#reanudar-una-transferencia) · [Hoja de ruta de los conectores](../docs/lumora-cde.md#hoja-de-ruta-y-pendientes-por-conector)

Complemento de Blender que vincula la escena con LumoraNet y exporta **IFC 4** y **GLB**.

## Panorámicas 16K en Recorridos 360°

Desde Lumora para Blender 0.275.0, inicia el vínculo y abre en LumoraNet **Recorridos 360° › Generar desde un modelo** o el asistente desde Interiorismo. Elige las vistas del modelo BIM o diseño, **Calidad › Blender Cycles fotorrealista › 16K** y las muestras. También puedes usar el motor del navegador. En modo navegador, mantén la pestaña abierta.

Para usar un archivo nativo, guarda el archivo .blend con al menos una cámara. En el paso **Origen** pulsa **Usar cámaras de Blender** y marca las vistas que quieres generar. Cada cámara conserva su posición y rumbo, con el horizonte nivelado. El proceso usa la escena activa guardada, sus materiales y sus luces, con scripts, secuenciador y composición desactivados. Si cambias el modelo, vuelve a guardar y selecciona otra vez las cámaras.

Para archivos BIM y diseños, el complemento recibe el GLB en bloques. Un segundo proceso de Blender importa la escena por vista y calcula los 512 mosaicos de 512 × 512 con Cycles en CPU. Conserva disponible la GPU de la sesión interactiva y no sustituye la escena abierta. El coste de CPU y la duración dependen de las muestras, luces y geometría. Solo se procesa una panorámica por vínculo. **Cancelar captura** interrumpe el trabajo en curso. En el modo de pestaña, si se pierde el vínculo, los temporales se eliminan al cerrar el vínculo o tras cinco minutos sin consultas.

### Continuar con el navegador cerrado

Elige **Blender Cycles** y **16K**. Activa **Continuar con el navegador cerrado** y espera el mensaje **Blender recibió el lote**. El proceso local necesita el equipo encendido, espacio en disco y acceso a la API para entregar el resultado. Conserva la misma revisión del .blend y sus texturas. La captura WebGL sigue disponible en la página.

El proceso guarda cada JPEG en el perfil de Blender y reintenta los envíos interrumpidos. Retira cada vista del disco tras su confirmación. La API comprueba el contexto, permisos y versión antes de incorporar todas las escenas juntas. Consulta **Notificaciones → Panorámicas 16K listas** para abrir el recorrido. Tras una interrupción, vuelve a enlazar Blender y abre el mismo modelo y perfil de navegador para consultar o reanudar. La autorización específica caduca en 14 días y se renueva al reanudar desde Lumora. Si hay un cambio de versión, revisa el recorrido antes de descartar el lote.

Se usa la API del sitio configurado en el complemento, o el puerto 3001 en desarrollo. Para una API separada configura la variable de entorno LUMORA_API_URL con la dirección HTTPS completa, incluido /api, antes de abrir Blender.

### Procesar varias cámaras en la pestaña y reanudar

Marca las vistas y pulsa **Generar**. Lumora procesa una vista cada vez. Con **Segundo plano** puedes seguir trabajando en la misma página mientras una tarjeta muestra la vista y el avance del lote. **Pausar** deja terminar el mosaico en curso. **Reanudar** continúa en la misma escena. Cycles conserva el modelo cargado mientras el vínculo está activo.

**Detener y guardar** interrumpe el proceso y conserva el avance local. Si cierras o recargas la pestaña, vuelve a entrar en el mismo contexto, elige la misma revisión del modelo o del .blend y abre el paso de calidad. Pulsa **Reanudar lote**. Se recuperan las vistas, muestras, motor y destino del lote original. Los JPEG de la vista en curso se guardan en IndexedDB de este navegador y se eliminan al confirmar la subida. Las vistas anteriores se reutilizan por su identificador. Una segunda pestaña no puede ejecutar el mismo lote a la vez.

Mantén disponible el almacenamiento del sitio. Al borrarlo se pierde el avance local. Si cambió el recorrido en el servidor, revisa el conflicto antes de generar un nuevo lote. **Descartar lote** borra el avance local y conserva el recorrido en Lumora. El procesamiento del navegador requiere mantener abierta la página y puede ralentizarse en pestañas inactivas.

El servidor genera un JPEG de 16.384 × 8.192 y sus niveles para el visor. Se mantiene el límite de 128 MiB por panorámica comprimida. Si se supera, reduce la resolución o el ruido del renderizado.

## Escenas grandes en Interiorismo

Con Lumora para Blender 0.272.0, en modo Objeto abre **N › Lumora › Interiorismo en Blender** y elige **Blender › Traer glTF**.
Los modelos grandes se agrupan automáticamente por planta y habitación en un archivo .lglb de Lumora.
Cada grupo contiene los datos de un glTF 2.0 con sus materiales, imágenes y propiedades.
Para reconocer la habitación se utiliza el IfcSpace de Bonsai, una propiedad como Habitación o Room
o una colección como «Habitación Sala». Las piezas sin habitación quedan en el grupo común del nivel.
Mantén las piezas visibles y seleccionables. Cada grupo admite hasta 4095 MiB. Si una sola pieza
supera ese límite, divídela en Blender. Reserva espacio temporal para dos copias del paquete y el grupo en curso.
Los modelos de más de 2047 MiB comparten una reserva de 16 GiB por biblioteca, independiente de la cuota ordinaria.
Tras verificar la transferencia, el visor usa la posición de la cámara y los límites de las piezas
para solicitar geometría y texturas de la vista. Al alejarse de una zona se liberan recursos
que ya no se usan. Mantén la conexión con LumoraCloud al recorrer el modelo.
Se conservan las texturas y materiales compatibles incluidos en el GLB y las propiedades BIM
exportadas. Los nodos procedimentales exclusivos de Blender deben hornearse antes de exportar.
Los archivos de más de 8 MiB viajan en bloques de 8 MiB. El panel muestra el porcentaje, los MiB y
los bloques que LumoraCloud confirmó. Al llegar al 100 % se verifica el archivo. Espera a que aparezca
el modelo y guarda el proyecto para conservar el nuevo origen.

- **Pausar** permite terminar el bloque en curso. Para continuar tras un corte o una recarga, vuelve
  al mismo proyecto en el mismo navegador y cuenta, abre **Blender** y elige **Reanudar glTF**.
  Si el vínculo se perdió, vuelve a introducir el código de Blender.
- La reserva dura 24 horas. Blender conserva hasta dos copias temporales mientras el vínculo siga
  activo. Si se cerró, se puede reexportar la escena para continuar solo si coincide su SHA-256.
  Si cambió, usa **Descartar transferencia** y vuelve a importar. Descartar libera la reserva pendiente.
- La versión 0.268.0 mantiene el envío directo de hasta 512 MiB. Las familias, los IFC y los envíos
  hacia Blender conservan los límites anteriores.

Para habilitarlo, instalar primero la API con las migraciones de Archivos 348, 349, 350, 351 y 352 y actualizar
Interiorismo. El almacenamiento S3 debe admitir carga multiparte, finalización condicional y lectura
por rangos. Configura el abandono de cargas multipartes incompletas después de dos días como
respaldo de la limpieza automática. El proxy debe aceptar bloques de 8 MiB y permitir que termine
la verificación del archivo completo.

## Instalación

1. Para el panel integrado, descarga `lumora_blender_windows_x64.zip` de una ejecución exitosa en [GitHub Actions](https://github.com/felipet73/LumoraTools/actions/workflows/ci.yml). Puedes seleccionar ese archivo directamente en Blender. Si tienes una descarga anterior llamada `lumora-blender-windows-x64.zip`, extrae ese archivo para obtener el instalador con guiones bajos. Requiere Windows x64 y [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).
2. En Blender, abre **Editar › Preferencias › Complementos › Instalar desde disco** y selecciona el ZIP.
   - En Blender 4.2 o posterior se instala como extensión; en 3.6–4.1, como complemento clásico.
3. Para abrir proyectos IFC en Blender, instala [Bonsai](https://extensions.blender.org/add-ons/bonsai/). El complemento puede exportar la geometría IFC 4 de una escena sin instalar dependencias adicionales.
4. Opcional: en las preferencias del complemento escribe la dirección de LumoraNet. Si la dejas vacía, usa `LUMORA_WEB_URL` o el servidor local de desarrollo.

## Uso

- En la vista 3D pulsa **N › Lumora › Lumora en Blender** o **Interiorismo en Blender**. Puedes iniciar sesión dentro del panel y seguir trabajando en la escena al lado.
- Arrastra el título del panel para moverlo dentro de la vista 3D. **Ocultar** lo reduce a una pestaña **Mostrar Lumora** y conserva la página. También puedes usar **Ocultar / mostrar panel** en la pestaña Lumora de Blender.
- Ajusta su ancho en las preferencias o usa **Cerrar** para cerrar el visor. Al cambiar de espacio de trabajo, el panel se oculta y recupera su posición al volver.
- Los botones con **↗** abren las mismas herramientas en tu navegador. El ZIP estándar `lumora_blender.zip` utiliza el navegador del sistema, también en macOS y Linux.
- **Crear IFC** guarda un IFC en disco sin pasar por Lumora.
- En el panel, abre **Familias**, busca un elemento de la biblioteca de Interiorismo y pulsa **Insertar en el cursor 3D**. Los elementos se añaden a la colección **Familias Lumora**.

## Editar un IFC de Autodesk Docs con Lumora 0.48.0

1. Activa Bonsai en Blender. Si tienes un IFC abierto, guárdalo y abre otro archivo de Blender antes de importar el siguiente. En modo Objeto, pulsa **N › Lumora › Abrir IFC de Autodesk Docs**.
2. Elige la conexión, cuenta, proyecto, carpeta y archivo IFC. Selecciona una versión y pulsa **Abrir en Blender**. Se descarga el IFC original de hasta 200 MB. Para modelos grandes, termina la carga en el panel de Bonsai.
3. Edita con las herramientas de Bonsai. Confirma las ediciones pendientes y vuelve al modo Objeto. Solo se devuelven los elementos del proyecto IFC, incluidos los nuevos que hayas asignado en Bonsai. Las mallas sueltas de la escena se excluyen.
4. En **Autodesk Docs › Modelo vinculado**, pulsa **Comprobar versión actual** y revisa el destino. Si partiste de otra versión, confirma que deseas publicar tu copia como versión siguiente. Esto conserva el historial y no fusiona automáticamente las ediciones de otras personas.
5. Pulsa **Publicar nueva versión**. Se guarda una copia del IFC en LumoraCloud y se publica en el archivo de origen. Si el archivo cambió después de comprobarlo, vuelve a revisar la versión antes de reintentar.

Cada apertura crea una carpeta local distinta en `Lumora/Blender/Modelos/Docs` con `modelo.ifc` y su referencia `modelo.json`, sin credenciales. El vínculo se recupera al abrir esa copia con Bonsai y actualizar el panel. Guarda el proyecto en Bonsai antes de cerrar Blender. Publicar no guarda el archivo .blend. Si mueves el IFC o usas Guardar como, usa la publicación manual para escoger el destino.

## Publicar en Autodesk Docs desde la versión 0.47.0

1. Si usas tu propia conexión, entra en **LumoraNet › Configuración › BIM y planos** y pulsa **Autorizar publicación en Docs**. La conexión para lectura permite explorar el proyecto. La publicación también requiere permisos de Autodesk sobre la carpeta.
2. Pulsa **N › Lumora › Subir a Autodesk Docs**. En el panel **Programa**, escribe un nombre y selecciona la conexión, la cuenta de Autodesk, el proyecto y la carpeta. Puedes entrar en subcarpetas o volver a una carpeta anterior pulsando su nombre.
3. Pulsa **Comprobar destino**. Revisa la ruta y confirma **Crear archivo en Docs** o **Publicar nueva versión**. Para conservar ambas alternativas como archivos independientes cambia el nombre antes de confirmar.
4. Se exporta el modelo visible como IFC y se guarda una copia en LumoraCloud (BIM por defecto). Si el archivo cambió en Docs, comprueba de nuevo el destino. Para reintentar puedes reutilizar el IFC guardado o volver a exportar la escena.

El acceso administrado por Lumora solo permite publicar con servicio activo, permisos de administración y proyecto asignado. Los ejemplos y las migraciones permanecen en modo lectura. Autodesk procesa la vista del archivo después de la carga.

## Autodesk SVF2 y AutoCAD

- **N › Lumora › Subir a Autodesk · SVF2** abre el formulario vinculado. Escribe un nombre, revisa la carpeta de LumoraCloud (BIM por defecto) y confirma la carga. Lumora valida el IFC del modelo visible y lo convierte con Autodesk Platform Services. En **Modelos** puedes seguir el progreso y abrir la vista 3D en Lumora BIM.
- **N › Lumora › Copiar código · AutoCAD** inicia el vínculo local. En la paleta Lumora de AutoCAD abre **Modelos › Cargar modelo actual de Blender**, pega el código y pulsa **Leer modelo actual**. Comprueba el dibujo y las unidades antes de **Insertar en el origen**. El bloque contiene caras 3D estáticas. Para llevarlo a otro equipo, usa **Programa › Preparar modelo actual para AutoCAD** y guarda el DXF.
- Conserva el código en privado y pulsa **Cerrar vínculo** al terminar. En desarrollo, el panel local de Blender en 4305 admite desde la paleta de AutoCAD en 4302 la conexión y la lectura GLB con código.

## Compilar el complemento

En Windows x64, con el SDK de .NET 10 y Python, ejecuta este comando desde la raíz del repositorio.

```powershell
python scripts/package.py
```

Instala `dist/lumora_blender_windows_x64.zip` para abrir Lumora dentro de Blender. Si falta el SDK o no se puede compilar el panel, el comando indica que generó el ZIP para el navegador del sistema. Puedes obtener el instalador de Windows ya compilado en GitHub Actions.

Usa `python scripts/package.py --standard` para generar el ZIP de Blender que abre el navegador del sistema. Si ya compilaste el host, `--blender-webview <carpeta>` empaqueta esa publicación de Windows x64.

## Vincular los modelos con Lumora

1. **Programa › Enviar modelo a Lumora** crea el IFC 4 (o un GLB) y lo guarda en Archivos del proyecto. El panel salta a **Modelos** y lo muestra:
   - el IFC en el visor **ThatOpen**;
   - el GLB en el visor **glTF**;
   - con **Autodesk**, el IFC se convierte con la cuenta de Autodesk conectada en Lumora BIM.
2. El mismo modelo aparece en la sección **Modelos** de los paneles de Revit, AutoCAD, Excel, Project y Navisworks. En Navisworks, **Agregar a Navisworks** lo suma al modelo federado.
3. **Modelos › Importar en Blender** trae a la escena un modelo de Lumora: IFC (se abre como proyecto de Bonsai), GLB/glTF, FBX u OBJ. Los archivos se guardan en `%LOCALAPPDATA%\Lumora\Blender\Modelos` (o `~/.local/share/Lumora/Blender/Modelos`).

Para importar un IFC hace falta Bonsai y que no haya otro proyecto IFC abierto en la sesión.

## Editar datos BIM antes de exportar

1. Selecciona una malla en modo Objeto. Abre **N → Lumora → Datos BIM · IFC y GLB**.
2. En **Asignar clase y nivel**, elige una clase IFC. Para cambiar de planta selecciona **Asignar nivel** y escribe el nombre o usa una sugerencia. **Sin cambios** conserva el campo de cada pieza. **Restablecer** recupera la clasificación original o automática.
3. Con **Añadir propiedad**, guarda texto, enteros, decimales o valores de sí/no. Pulsa una propiedad para editarla. La X retira el valor de Lumora y recupera el original si ya existía en Blender.
4. Para modificar varias mallas activa **Aplicar a las mallas seleccionadas** en el diálogo. Por defecto solo cambia la malla activa. El nivel es un dato de clasificación y conserva la posición de la geometría.
5. Guarda el archivo Blender para conservar los cambios. Usa **Crear IFC** o **Crear GLB** en la pestaña Lumora para exportar la escena visible sin conexión. Revisa las propiedades antes de compartir el archivo.

Las propiedades editadas se exportan como **Lumora_Propiedades**. Si usas Bonsai, los cambios de Lumora se aplican en la copia de exportación y conservan el proyecto IFC de origen. La edición de otros conjuntos de propiedades nativos de Bonsai se realiza en Bonsai.

## Cómo se arma el IFC

Las asignaciones de Lumora tienen prioridad. Con Bonsai se conservan los elementos representados y se añaden las mallas sueltas a la copia. Sin Bonsai o con una plantilla vacía se genera un IFC 4 a partir de las mallas visibles.

| Escena de Blender | IFC |
| --- | --- |
| Archivo `.blend` | `IfcProject` |
| Escena | `IfcSite` e `IfcBuilding` |
| Colección del objeto | `IfcBuildingStorey`, con la cota más baja de sus objetos |
| Objeto malla | Elemento con su geometría (`IfcPolygonalFaceSet`) |
| Nombre del objeto (muro, losa, columna, viga, puerta, ventana, cubierta, escalera, baranda, zapata…) | Clase IFC (`IfcWall`, `IfcSlab`…) |
| Propiedad personalizada `ifc_class` | Clase IFC explícita |
| Material activo | `IfcMaterial` |
| Propiedades personalizadas | `Lumora_Propiedades` |
| Área y volumen calculados | `Qto_LumoraCantidades` (`GrossSurfaceArea` y `GrossVolume`, este solo en mallas cerradas) |

El módulo `ifc_builder.py` no depende de Blender y tiene pruebas automáticas (`tests/test_ifc_builder.py`).

## Seguridad del vínculo

- El servidor escucha solo en `127.0.0.1`.
- Cada petición necesita un token aleatorio que viaja en el fragmento `#` de la URL, que el navegador no envía a ningún servidor.
- Solo acepta el origen de LumoraNet configurado.
- Limita el tamaño de las peticiones: 1 MB en general y lo justo para un modelo de 200 MB en Blender, que recibe modelos para importar.
- Las acciones se ejecutan en el hilo principal de Blender.
- Blender nunca recibe credenciales de Lumora: el panel sube los archivos con la sesión del usuario.
- El panel integrado guarda su sesión en el perfil local de WebView2 en `%LOCALAPPDATA%\Lumora\Blender\WebView2`. El complemento entrega la URL al WebView por una tubería privada, incluida la parte del vínculo que va en el fragmento.

### Clasificar con IA

En modo Objeto, abre **N → Lumora → Datos BIM · IFC y GLB → Clasificar con IA**.
Con el panel vinculado y la IA configurada, elige la selección, las mallas visibles o **Todo el modelo**.
Esta última opción incluye las mallas ocultas de la escena activa y avisa de las que se omiten por ser de
solo lectura o no tener caras. Prepara los lotes y revisa el total antes de empezar. Cada lote de hasta
40 mallas realiza una consulta de IA. Puedes indicar, por ejemplo, «Planta baja a 0 m y planta alta a 3,20 m».
Se envían el nombre, la clase y el nivel actuales, el nombre del material activo y medidas de la malla
evaluada en coordenadas mundiales. Los vértices y las propiedades personalizadas quedan fuera de la consulta.

El panel compara las cotas del modelo y comparte referencias de niveles y nombres y tipos de propiedades
entre lotes. Si una consulta falla, reanuda desde el lote pendiente en la misma pestaña.
Al terminar, revisa el conjunto completo. Filtra las propuestas, ajusta los valores y marca los campos
que quieras guardar. Descartar la revisión deja el modelo intacto.
El área representa la superficie de todos los triángulos, no el área en planta.
**Aplicar** guarda los cambios en los datos BIM de Lumora para IFC y GLB, sin requerir Bonsai.
Puedes cambiar la selección mientras revisas. Si borras o modificas una malla analizada, su
geometría o sus datos, genera una nueva propuesta.
Puedes deshacer la aplicación en Blender con **Ctrl+Z**.

### Selección y edición de lotes en la revisión

Desde la versión 0.14.0, pulsa el nombre de una malla en la revisión para seleccionarla y
encuadrarla en la vista 3D. Si seleccionas en Blender, el panel busca la ficha del objeto activo,
incluso en otra página. Usa el modo Objeto. El complemento respeta la visibilidad y los bloqueos
de selección. Si la malla está oculta o fuera de la vista local, hazla visible antes de enfocarla.

En **Editar por lotes**, elige la selección de Blender o los resultados de la revisión, que pueden
abarcar varias páginas. Las correcciones quedan pendientes en el panel. Solo **Aplicar** escribe
los campos marcados de las fichas aprobadas, aunque cambies la selección o el filtro.

### Visibilidad temporal y alertas de revisión (0.15.0)

Combina los filtros de clase IFC, nivel y confianza con la búsqueda. Puedes aislar, ocultar o
mostrar una ficha, los resultados de todas las páginas, las mallas elegidas para el lote o la
selección de Blender. **Aislar** oculta las demás mallas visibles de la capa activa. **Mostrar**
respeta las colecciones desactivadas y las restricciones de la vista local.

**Resaltar en Blender** usa el color de objeto en vista sólida. Rojo indica un conflicto o
un dato inválido, ámbar indica confianza baja y violeta identifica niveles unificados por cota.
No se reemplazan materiales. **Restaurar vista** recupera los colores, el sombreado y la
visibilidad anteriores. También puedes hacerlo desde **N → Lumora → Datos BIM → Restaurar
vista de revisión** si pierdes la conexión con el panel.

La vista se restaura antes de aplicar, guardar el .blend o exportar el modelo IFC o GLB desde
Lumora. Al descartar la revisión se eliminan los cambios pendientes en el panel.


### Decisiones y autoguardado en LumoraCloud (0.22.0)

Cada propuesta empieza **Pendiente**. Comprueba los valores y marca los campos que
quieres aplicar. Pulsa **Aprobar** o **Rechazar** en la ficha. Para aprobar debes
marcar al menos un campo y corregir los errores. Si editas una ficha ya revisada,
vuelve a pendiente. Puedes cambiar la decisión y deshacer el último lote.

**Decidir por lotes** permite aprobar o rechazar pendientes de la selección de Blender,
los elegidos en el panel o todos los resultados filtrados, incluso de otras páginas.
**Volver a pendiente** reabre las decisiones del lote. Usa **Pendiente anterior** y
**Siguiente pendiente** para recorrer las fichas que cumplen los filtros.

1. Guarda el `.blend` **antes** de iniciar la revisión. En **Clasificar BIM con IA**,
   el panel guarda automáticamente propuestas, decisiones, correcciones, casillas,
   filtros, selección de lote y posición. Espera a **Guardado en LumoraCloud** antes
   de cambiar de equipo. También puedes usar **Guardar avance y salir**.
2. Pulsa **Aplicar** para escribir solo los campos marcados de los aprobados.
   Si quedan pendientes, la revisión sigue abierta. Los ya aplicados salen de la
   lista y se conservan los rechazos. Cada aplicación se puede deshacer en Blender.
   **Guarda el .blend actualizado** para poder continuar tras cerrar Blender.
3. Abre ese archivo con el mismo nombre y escena, incluso desde otra carpeta o equipo.
   Usa la misma cuenta, contexto y proyecto y pulsa **Continuar revisión**.
   Se comprueba que coincidan las mallas y sus datos antes de reanudar sin nuevas
   consultas a la IA. Si se modificó el modelo, recupera la versión correspondiente.
4. Al aplicar los últimos aprobados sin pendientes se elimina el borrador. Puedes
   eliminarlo manualmente si decides finalizar con todos los demás rechazados.

LumoraCloud guarda el avance privado por usuario, contexto, proyecto, nombre de
archivo y escena. Por defecto se sincroniza solo la revisión.
Si falla, queda una copia local en la configuración de Blender, en
`lumora/bim-reviews`. Usa **Reintentar guardado** al recuperar la conexión.
Si cambia la versión en otro equipo, el panel avisa antes de sustituir la copia local.

### Continuar en otro equipo con el archivo de Blender

1. Guarda el archivo en Blender antes de iniciar la revisión. Si el panel ya estaba
   abierto, pulsa **Actualizar archivo actual**. Guarda también las imágenes editadas.
   Activa **Empaquetar texturas y recursos externos** si quieres incluir los
   recursos compatibles en cada copia de esta sesión. Blender prepara la copia en
   segundo plano, sin empaquetar ni cambiar las rutas del archivo de trabajo.
   Las bibliotecas enlazadas pueden incluirse completas, incluso si solo usas una
   parte. Comprueba que quieras guardarlas en tu cuenta.
2. En **Clasificar BIM con IA**, pulsa **Guardar .blend y avance**. Se toma una
   copia del archivo completo en memoria, incluidas las escenas y objetos que queden
   fuera de la revisión. Se guarda como archivo independiente en **Documentos**
   de tu cuenta personal de LumoraCloud. Cada copia consume cuota y puede ocupar
   hasta 200 MiB sin comprimir, incluidos los recursos. Si faltan archivos, hay
   imágenes sin guardar o al empaquetar quedan referencias externas, el panel
   muestra una advertencia. Cancela para corregirlas y conservar el avance o
   confirma para guardar una copia incompleta.
3. Espera a **Copia vinculada**. Las decisiones siguientes actualizan el avance
   vinculado sin subir de nuevo el modelo. Si vas a aplicar cambios por partes,
   puedes marcar **Crear otra copia al aplicar aprobados si quedan pendientes**
   para esta sesión. Si dejas esa casilla desmarcada, vuelve a guardar el archivo
   actualizado tras aplicar cambios. Una copia anterior incompatible se conserva
   en Documentos, pero se desvincula de la revisión.
4. En otro equipo, abre Blender con el complemento 0.22.0 y selecciona la misma
   cuenta, contexto y proyecto. En **Clasificar BIM con IA** elige **Abrir .blend
   desde LumoraCloud**. Selecciona el archivo y la escena. En **Buscar faltantes
   al abrir** puedes dejar **Solo comprobar** (predeterminado), elegir
   **LumoraCloud personal** o elegir **Carpeta local** y seleccionar una carpeta
   con sus subcarpetas. Guarda los cambios del archivo actual antes de pulsar
   **Abrir y continuar revisión**.
5. El complemento verifica el archivo y abre una copia local en una carpeta nueva
   de `DATAFILES/lumora/cloud-models`, con la interfaz actual y la ejecución automática
   de scripts desactivada. Después comprueba que el modelo corresponda al avance.
   La búsqueda se basa en los recursos que faltan en este equipo, incluidos los
   de copias anteriores a la versión 0.20.0.
6. Si varias versiones tienen el mismo nombre, **Comparar recursos** permite
   verlas juntas y elegir una. Activa **Previsualizar antes de vincular** si
   también quieres revisar las coincidencias únicas. Las alternativas muestran
   la carpeta, el tamaño y, cuando es posible, la fecha y las dimensiones. Usa
   **Ampliar** para ver mejor una textura. Ningún duplicado se elige por defecto.
7. Selecciona las versiones que quieras y pulsa **Vincular selección**.
   **Cancelar** mantiene la revisión abierta sin aplicar los archivos de esa
   búsqueda. Si faltan recursos, selecciona otra fuente y pulsa **Buscar y vincular**.
8. El complemento copia los archivos elegidos junto al modelo descargado. La
   carpeta local se consulta en el equipo y sus rutas no se envían a la nube.
   **Ctrl+S** conserva los cambios en disco. Para llevarlos a otro equipo, usa
   **Guardar vínculos en LumoraCloud** durante la revisión. El panel crea otra copia
   con el avance y empaqueta los recursos compatibles, incluidas las bibliotecas
   enlazadas completas. El límite sigue siendo 200 MiB. La copia anterior queda
   en Documentos. Si quedan recursos externos, el panel avisa antes de subir.
   Cada nueva copia debe empaquetar los recursos para seguir siendo portátil.

La búsqueda compara el nombre y la extensión sin distinguir mayúsculas. Un
nombre coincidente puede corresponder a otra imagen. Si el propio modelo tiene
varias rutas distintas con el mismo nombre, se conserva la resolución manual de
Blender. Los mosaicos UDIM requieren el conjunto completo.

Se admiten imágenes, mapas HDR, fuentes, audio, vídeo y otros recursos de datos
compatibles de hasta 200 MiB por archivo. Los scripts y las bibliotecas externas
`.blend` no se vinculan automáticamente. Para revisar manualmente las referencias
restantes usa **Archivo → Datos externos → Buscar archivos perdidos**.

El informe muestra hasta diez nombres por grupo, sin directorios. El empaquetado
nativo puede dejar fuera vídeos, secuencias de imágenes, cachés y archivos de los
que dependen las bibliotecas enlazadas. Transfiérelos por separado. Las rutas
gestionadas por otros complementos pueden quedar fuera de la comprobación.

### Historial de versiones del .blend en LumoraCloud

Cada **Guardar .blend y avance**, **Guardar vínculos en LumoraCloud** o copia
automática al aplicar aprobados conserva el archivo, sus referencias y el avance
de ese momento. Los autoguardados de la revisión actualizan el borrador activo.
Para volver a un punto concreto, guarda una copia en ese momento.

1. Si estás revisando, pulsa **Guardar avance y salir**. En **Clasificar BIM con IA**
   pulsa **Abrir .blend desde LumoraCloud** y elige archivo y escena.
2. Pulsa **Historial de versiones**. Si el borrador terminó, se abre el historial
   directamente. Selecciona una fila para consultar su miniatura, fecha, tamaño,
   recursos y recuentos de revisión sin cerrar tu escena. La vista previa usa
   la miniatura de Blender o una vista simplificada de las mallas.
3. Guarda los cambios locales antes de pulsar **Restaurar esta versión**.
   Elige dónde buscar archivos faltantes, si corresponde. Se descarga una copia
   nueva y se comprueban el archivo y las mallas antes de actualizar LumoraCloud.
   Se recuperan las propuestas, decisiones, campos, filtros y posición guardados.
   Restaurar crea una versión que reutiliza el archivo original de Documentos.
   Si cambió el avance asociado a la copia actual, se conserva antes de restaurar.
   Si el borrador no tiene archivo compatible, guarda su .blend antes de restaurar.

Al finalizar la revisión o eliminar el borrador se conservan las versiones.
Cada versión requiere que su archivo siga disponible en Documentos. Las copias
anteriores a 0.22.0 solo se incorporan si aún están vinculadas al avance cuando
vuelves a guardarlo. Pueden carecer de miniatura. Los archivos que permanecieron
externos dependen de su ubicación o de la búsqueda de faltantes. Para que las
texturas viajen con cada versión activa **Empaquetar texturas y recursos externos**.

### Comparar dos versiones en Blender (0.23.0)

1. En **Modo Objeto**, abre **Clasificar BIM con IA → Abrir .blend desde
   LumoraCloud**. Elige archivo y escena y entra en **Historial de versiones**.
   Con dos o más copias disponibles, pulsa **Comparar versiones**.
2. Elige la versión **Base** y la de destino en **Comparar con**. La flecha
   doble invierte la comparación. Pulsa **Comparar en Blender**.
3. El visor temporal muestra en verde los objetos agregados, en rojo los
   eliminados (con la geometría de la base) y en ámbar los modificados.
   Pulsa un recuento para aislar ese grupo. **Modelo completo** incluye los
   objetos sin cambios en gris. Puedes buscar por nombre, propiedad, valor,
   material o textura y pulsar **Enfocar** para ver una pieza sola.
4. Pulsa **Cerrar comparación** para recuperar el encuadre y el sombreado.
   También está disponible en la pestaña Lumora de la barra lateral de Blender.
   Salir del historial, guardar, abrir otro archivo o deshacer cierra la vista.

Las dos copias (hasta 200 MiB cada una) se descargan y verifican por separado.
Un proceso local de Blender las lee con la ejecución automática de scripts
desactivada. La comparación no importa objetos a tu escena, no restaura ninguna
versión y conserva el avance de la revisión.

Se emparejan objetos por identificador persistente único, como GlobalId, o por
nombre. Un cambio de nombre sin identificador fiable puede aparecer como una
baja y un alta. Se comparan geometría evaluada, transformación, propiedades BIM
y personalizadas, asignaciones por cara, parámetros y conexiones de materiales,
mapas UV y referencias a imágenes. Se muestran hasta 30 valores cambiados por
objeto. Para detectar cambios de contenido con el mismo nombre, **empaqueta
las texturas** al guardar cada copia. En imágenes externas se compara el vínculo.

Cada versión dispone de un presupuesto de dibujo de 1,5 millones de triángulos.
Los objetos que lo exceden y los que carecen de superficies se representan con
cajas. El panel indica cuántos hay. El análisis se hace sobre la geometría real.

### Recuperar piezas de una versión anterior (0.24.0)

Con el modelo de destino abierto en **Modo Objeto**, entra en **Clasificar BIM
con IA → Abrir .blend desde LumoraCloud → Historial de versiones**. El nombre
del .blend y el de la escena deben coincidir. Puedes conservar ediciones locales
sin guardar. Si estás en una revisión BIM, guarda el avance y sal primero.

1. Selecciona la versión de origen y pulsa **Restaurar elementos seleccionados**.
   También puedes marcar **Recuperar de V…** en los resultados de la comparación
   y pulsar **Restaurar de V…**. La versión base aporta los objetos. La versión
   de destino siempre es la escena abierta en Blender.
2. Marca las piezas en la lista o pulsa **Usar selección de Blender** para
   sustituir las marcas por la selección del visor. Puedes buscar por objeto,
   material o textura y marcar todos los resultados. Filtrar conserva las marcas.
3. Pulsa **Revisar selección**. Comprueba qué objetos se reemplazarán, incluidos
   sus cambios locales, y cuáles se volverán a añadir. Un identificador único
   permite reconocer una pieza renombrada. Si falta, comprueba la coincidencia
   por nombre. Los casos ambiguos, las bibliotecas vinculadas y los objetos
   compartidos entre escenas quedan protegidos.
4. Pulsa **Confirmar restauración**. Se recuperan objetos completos, con sus
   datos BIM y personalizados, mallas, materiales y texturas empaquetadas.
   Las imágenes externas conservan sus rutas y pueden requerir revinculación.
   Los padres y armaduras que siguen presentes se reutilizan. Si faltan,
   inclúyelos en la selección. Las piezas recuperadas vuelven a una colección
   de origen disponible o a la colección principal de la escena.
5. Con el deshacer global activado puedes revertir el lote con **Ctrl+Z**.
   Guarda el resultado cuando lo hayas verificado. La operación no sobrescribe
   el archivo en disco ni altera el historial o el avance en LumoraCloud.
   Si cambió la geometría revisada, vuelve a analizarla antes de aplicar
   sugerencias BIM anteriores.

El panel verifica la autorización de la copia antes de descargarla y antes de
aplicar. La selección se procesa localmente. Si la copia cambia, el acceso deja
de estar disponible o una pieza revisada cambia de identidad, vuelve a cargar
la lista y revisa la selección.

### Elegir qué recuperar y previsualizar en Blender (0.28.0)

Dentro de **Restaurar elementos seleccionados**, cada pieza existente tiene sus
propios botones. **Completo** recupera el objeto original, incluidos el nombre,
la jerarquía y la animación. Al elegir un componente pasas al modo parcial.
Puedes combinar varios componentes por pieza en el mismo lote.

| Opción | Qué recupera |
| --- | --- |
| Geometría | Datos base de la malla o curva. Se mantienen los modificadores actuales. |
| Posición | Coordenadas X, Y y Z en el espacio global. Conserva rotación y escala. |
| Propiedades | Propiedades personalizadas del objeto y sus datos, incluidos los campos BIM. |
| Materiales | Materiales, sombreadores, ranuras y asignación a caras. Mantiene las imágenes y los UV actuales si no eliges Texturas. |
| Texturas | Imágenes de los nodos, vínculos, opciones de muestreo y mapas UV. Conserva los parámetros del material si no eliges Materiales. |

Si falta el objeto, solo se ofrece la recuperación completa. Para cámaras,
luces y otros objetos sin malla o curva se ofrecen posición y propiedades.
Si las ranuras, los nodos de imagen o las caras son incompatibles, el panel
indica qué opciones combinar. Las imágenes externas deben seguir disponibles.

1. Pulsa **Revisar selección** y después **Previsualizar en Blender**. Blender
   evalúa en una copia temporal los objetos elegidos y sus cambios sin guardar.
   La vista 3D se abre en **Después**. No se insertan objetos en la escena.
2. Arrastra con el botón central para girar, usa la rueda para el zoom y
   Mayús + botón central para desplazar la vista. El panel también permite
   girar en pasos de 15°, acercar, alejar y **Encuadrar** ambas versiones.
3. Alterna **Antes**, **Superponer** y **Después** sin perder el ángulo.
   En **Superponer**, ajusta **Opacidad de Después** con el deslizador o las
   flechas del teclado. 0 % muestra el estado actual y 100 % la restauración
   propuesta. Cada versión tiene su propia profundidad para evitar parpadeos
   en caras coincidentes. La navegación y la mezcla se calculan localmente.
4. **Ocultar vista previa** restaura la vista original. También puedes cerrarla
   en la pestaña Lumora de Blender. El panel muestra coordenadas y hasta 30
   cambios de propiedades por pieza. **Editar selección** permite cambiar
   componentes y **Cancelar** descarta la propuesta.
5. Solo **Confirmar restauración** aplica los componentes elegidos.
   La autorización de la versión y el estado local se comprueban de nuevo.

El visor interactivo usa iluminación simplificada y aproxima los materiales
con el color base, la rugosidad y las imágenes conectadas directamente al
color base de Principled BSDF. Cada versión admite hasta 1,5 millones de
triángulos y 4 megapíxeles de muestras de textura, con un máximo de 1024 px
por lado. Se indican las piezas que requieren cajas por el límite o su tipo.
**Render Cycles** genera dos imágenes fijas con luz de estudio para revisar
acabados complejos. **Volver a 3D** permite seguir explorando. Con el
complemento 0.25.0 solo está disponible la vista fija.

### Seleccionar y editar desde la vista previa 3D

En **Restaurar elementos seleccionados**, puedes comenzar de dos formas.

- **Seleccionar en 3D** explora los resultados compatibles del buscador cuando
  la lista está desmarcada. La vista muestra todas esas piezas, pero ninguna
  se incluye en la restauración hasta que elijas una opción. Si ya marcaste
  piezas, usa **Limpiar selección** para entrar en este modo.
- Si quieres trabajar con un grupo pequeño, marca las piezas, pulsa **Revisar
  selección** y después **Previsualizar en Blender**. Se conservan las opciones
  elegidas previamente para el grupo.

Haz clic izquierdo en una pieza del visor o usa **Seleccionar** en su tarjeta.
El contorno celeste identifica la pieza activa y el panel muestra su nombre y
los campos que cambian en la propuesta visible. Haz clic en el fondo para
quitar el foco. En **Superponer**, si dos piezas de versiones distintas coinciden,
se elige primero la versión más visible. Otro clic alterna entre las dos.
Una versión con opacidad cero queda fuera de la selección.

Activa **Resaltar diferencias** para identificar en rojo el estado previo de las
piezas modificadas y en ámbar el propuesto. El verde indica una pieza recuperada
y el gris indica que no se detectaron diferencias. El visor puede combinar los
colores en **Superponer**. **Ver materiales** recupera el sombreado habitual.
Los colores son temporales y la selección del archivo abierto se conserva.

1. Selecciona **Completo**, combina componentes o usa **Omitir**. Puedes preparar
   varias piezas antes de actualizar. Una pieza eliminada se recupera completa.
2. Pulsa **Actualizar vista 3D**. La propuesta anterior permanece en pantalla
   mientras Blender calcula la siguiente. Se conservan el ángulo, el zoom y la
   mezcla. Las piezas omitidas se pueden volver a incluir desde la lista.
3. Comprueba el resultado y el número de piezas antes de **Confirmar restauración**.
   Si quedan ajustes pendientes, la confirmación está desactivada. **Cancelar**
   sale sin cambiar el modelo. Cada actualización y la confirmación vuelven a
   validar la versión de LumoraCloud. Las selecciones se procesan en el equipo.

Esta edición requiere la vista 3D y el complemento 0.27.0 o posterior. El render de Cycles
sigue siendo una imagen fija. El detector compara mallas evaluadas, transformaciones,
nombre, propiedades, materiales, UV, vínculos e imágenes empaquetadas. No detecta
cambios exclusivos de la animación en otros fotogramas ni el contenido anterior
de un archivo externo sin empaquetar que conserve la misma ruta.

### Selección múltiple y restauración por lotes (0.28.0)

1. Usa **Seleccionar en 3D** para explorar las piezas compatibles o abre la
   vista previa de un grupo ya marcado. Con un clic eliges una pieza.
   **Mayús + clic** añade o quita piezas sin perder las demás. También puedes
   usar las casillas de la lista. El contorno celeste identifica el grupo.
2. En **Tipo de cambio** filtra la propuesta visible por estado (modificadas,
   recuperadas o sin cambios) o por componente (geometría, posición, rotación
   o escala, propiedades, materiales, texturas o nombre). Una pieza puede
   aparecer en varios filtros. **Seleccionar resultados** incluye todas las
   coincidencias, incluso las que quedan detrás de otras o fuera de la página
   actual de la lista. Las recuperadas se ven en **Después**.
3. **Aislar selección** deja a la vista el grupo elegido. Puedes afinar el
   filtro o deseleccionar piezas sin modificar el aislamiento. **Salir del
   aislamiento** conserva el filtro. **Mostrar todo** quita ambos límites.
   Los filtros reducen la selección activa, pero conservan los ajustes de
   restauración. El panel avisa si hay piezas incluidas fuera de la vista.
4. En **Restaurar por lote**, **Completo** incluye cada pieza entera y
   **Omitir** la excluye. Un guion indica que algunas piezas tienen marcada
   esa opción. Al pulsarla, se añade a todas las compatibles y se conservan
   los demás componentes elegidos de forma explícita. Si ya estaba marcada
   en todas, se quita. Si era la última opción, la pieza se omite.
   Para asignar exactamente los mismos componentes a un grupo, pulsa
   **Omitir** y luego marca los que quieras. Las fracciones indican cuántas
   piezas admiten el componente. Las eliminadas requieren **Completo**.
5. Pulsa **Actualizar vista 3D**. Revisa el total y, si has filtrado o aislado
   piezas, usa **Mostrar todo** para comprobar la propuesta completa. Solo
   **Confirmar restauración** aplica el lote al archivo. Puedes deshacerlo
   con Ctrl+Z. El aislamiento se limita al visor de la propuesta.

Los controles de grupo necesitan la versión 0.28.0 del complemento y el panel
actualizado. En 0.27.0 permanece disponible la selección individual.

### Rectángulo, lazo y grupos de selección (0.29.0)

En **Restaurar elementos seleccionados**, usa **Seleccionar en 3D** para explorar
las piezas compatibles. Si ya elegiste un lote, abre **Revisar selección →
Previsualizar en Blender** para limitar el trabajo a esa propuesta.

- Elige **Rectángulo** o **Lazo** y arrastra con el botón izquierdo en la vista
  3D. Al soltar, quedan seleccionadas las piezas con alguna superficie visible
  dentro del trazo. El lazo se cierra automáticamente. Usa **Mayús** al empezar
  para sumar, **Ctrl** para restar y **Esc** o clic derecho para cancelar.
  **Clic** vuelve a la selección individual.
- Se respetan el aislamiento, el filtro y la profundidad. En **Superponer** se
  consideran ambas capas si se ven. Para seleccionar una sola usa **Antes**
  o **Después**. Las piezas completamente tapadas no entran en el trazo.
- Abre **Grupos de selección**, escribe un nombre y pulsa **Guardar grupo**.
  **Seleccionar grupo** sustituye la selección activa. **Añadir a selección**
  la combina con otro grupo. El contador muestra las coincidencias visibles
  sobre el total. Para recuperar piezas filtradas pulsa **Mostrar todo** y
  selecciona de nuevo el grupo. Si quedan fuera de la propuesta, vuelve a
  **Seleccionar en 3D** con la búsqueda vacía.
- **Actualizar grupo** sustituye sus miembros por la selección actual y
  **Eliminar grupo** borra la lista guardada. Ambos piden confirmación.
  Estas acciones conservan las opciones de restauración que ya has elegido.
- Elige los componentes en **Restaurar por lote**, pulsa **Actualizar vista 3D**
  y revisa el total antes de **Confirmar restauración**. El grupo solo guarda
  la selección. Para restaurar exclusivamente el grupo, parte de una propuesta
  vacía con **Seleccionar en 3D**.

En 0.29.0 los grupos se guardan solo en la configuración local de Blender.
Desde 0.30.0 también se sincronizan con LumoraCloud. Entre versiones se
usa el identificador persistente y el tipo de cada pieza. Si falta el
identificador en ambas versiones se compara el nombre exacto y el tipo.
Las identidades ambiguas se excluyen. Conviene revisar las coincidencias
si se han reutilizado nombres. Se requiere el panel actualizado y el
complemento 0.29.0 para las nuevas herramientas.


### Sincronizar grupos con LumoraCloud (0.30.0)

1. Instala Lumora Blender 0.30.0 y usa el panel actualizado. En el primer
   equipo abre **Historial de versiones → Restaurar elementos seleccionados**.
   Los grupos anteriores de ese modelo se sincronizan automáticamente.
2. Al crear, sustituir o eliminar un grupo, el panel guarda el cambio en el
   equipo y lo envía a tu espacio privado. En **Grupos de selección** comprueba
   que aparezca **Sincronizado con LumoraCloud** antes de cambiar de equipo.
3. En el otro equipo inicia sesión con la misma cuenta, contexto y proyecto.
   Abre el mismo modelo y escena desde LumoraCloud y entra en la revisión de
   cualquier versión. En **Seleccionar en 3D → Grupos de selección** elige
   el grupo y pulsa **Seleccionar grupo** o **Añadir a selección**.
4. Las piezas ausentes o filtradas siguen guardadas en el grupo. Para
   sustituir sus miembros por la selección visible utiliza **Actualizar grupo**.
   La sincronización por sí sola no aplica una restauración.

Durante la revisión se consultan los cambios cada 45 segundos. Puedes usar
**Sincronizar** para comprobarlos antes. Si falla la conexión, los cambios
quedan pendientes en el equipo. Se reintentan al recuperar la conexión, cada
15 segundos durante la revisión y al volver a abrirla en el equipo de origen.
Las modificaciones de grupos diferentes se combinan. Ante ediciones
simultáneas del mismo grupo, se conserva la selección remota y se guarda
la variante local con el sufijo «(copia)». Una edición simultánea con un
borrado conserva la selección editada.

Se sincronizan el nombre de cada grupo y las claves de identidad de sus
piezas, con un máximo de 2048 grupos y 400 000 pertenencias por modelo.
La vista, los trazos y las opciones de restauración permanecen en el equipo.
Los grupos son independientes del historial. Restaurar una versión anterior
del .blend no revierte los grupos. Cambiar el nombre del archivo o de la
escena identifica un modelo diferente.

### Compartir grupos con el proyecto (0.31.0)

1. Activa el proyecto en Lumora y abre **Restaurar elementos seleccionados →
   Seleccionar en 3D**. En **Grupos de selección** guarda o elige un grupo
   privado. En **Grupos del proyecto** comprueba su nombre y pulsa **Compartir grupo**.
2. Marca los permisos para cada miembro y confirma **Compartir copia**.
   El grupo privado y la copia del proyecto se actualizan por separado.
   Se comparten el nombre y los identificadores de las piezas. El archivo
   .blend, las texturas y las revisiones privadas conservan sus propios accesos.
3. Cada miembro abre su revisión autorizada del mismo modelo (mismo nombre de
   archivo y escena). En **Grupos del proyecto** puede **Actualizar lista** y
   elegir una copia. Las acciones disponibles dependen de sus permisos.

| Permiso | Alcance |
| --- | --- |
| Usar | Seleccionar las piezas visibles o sumarlas a la selección actual. |
| Modificar | Sustituir el contenido completo de la copia por la selección actual, previa confirmación. |
| Eliminar | Borrar la copia para todos los miembros, previa confirmación. |

Los permisos son independientes. Para modificar o eliminar también se
requiere permiso de contribución en el proyecto. Solo quien comparte
administra los **Permisos**. Puede desmarcar todos y confirmar **Retirar
acceso**. El límite es de 50 miembros por copia. La consulta requiere
conexión. Si otro miembro modifica la copia, actualiza la lista y revisa la
nueva versión antes de confirmar. Retirar permisos impide nuevos accesos.
Las piezas ya seleccionadas en una vista local siguen seleccionadas.

Lumora registra los cambios de la copia como actividades de conocimiento
para los participantes afectados. La consulta genera una actividad personal.
Abrir la lista o sincronizar grupos privados no genera actividades.

### Abrir una selección desde su actividad (0.32.0)

1. Abre la actividad del grupo en LumoraNet con el proyecto activo. En
   **Resumen** revisa el nombre, la versión actual y el número de piezas.
   Pulsa **Abrir en Blender**. También puedes hacerlo en la vista previa
   de la actividad del proyecto.
2. En el equipo que quieras usar, abre Blender con el panel Lumora vinculado
   a la misma cuenta, contexto y proyecto. La solicitud dura cinco minutos
   y puedes cancelarla. Un nuevo envío sustituye al anterior.
3. En modo Objeto, elige **Seleccionar y enfocar** para usar la escena
   abierta o **Abrir y enfocar** para cargar tu copia de LumoraCloud.
   Guarda antes los cambios pendientes si vas a cambiar de archivo.
   Si falta la copia, abre el archivo autorizado con el mismo nombre y
   la misma escena y pulsa **Reintentar**. Cierra cualquier comparación
   o restauración antes de confirmar.

El permiso **Usar** es independiente de **Modificar** y **Eliminar**.
Por defecto, la actividad mantiene privado el archivo de quien creó el grupo.
Lumora comprueba los permisos vigentes y la versión antes de entregar la
selección a un solo equipo. Si el grupo cambió, vuelve a enviar la solicitud.

Blender selecciona y encuadra solo las coincidencias visibles y seleccionables.
Usa el tipo y el identificador persistente de cada objeto o, cuando no existe,
su tipo y nombre. El panel cuenta las ausentes, ambiguas, ocultas o bloqueadas.
Si ninguna coincide, conserva la selección de la escena. Esta acción no
restaura geometría ni aplica los cambios de la revisión.

### Compartir el .blend con texturas (0.33.0)

En **Grupos del proyecto → Compartir grupo**, elige **Modelo completo**
en **Contenido para compartir**. También puedes adjuntar, sustituir o retirar el archivo de una
copia existente desde **Permisos**.

- **Modelo completo · LumoraCloud** reutiliza la versión de la vista previa si fue
  empaquetada y su informe confirma que está completa.
- **Modelo completo · Blender** crea una copia del documento actual en tus
  Documentos personales. Puede ser distinta a la versión en vista previa.
  Guarda los cambios de las imágenes y corrige los recursos faltantes o
  externos antes de compartir. El límite del paquete es de 200 MB.

Marca **Descargar .blend** para cada destinatario. Esta opción también activa
**Usar**. Dar acceso a la selección por sí solo deja el archivo privado.
El permiso permite descargar el modelo entero, incluidas otras escenas,
objetos ocultos y recursos empaquetados. Comprueba su contenido antes de
confirmar. La referencia se mantiene fija aunque guardes versiones nuevas.

En la actividad, pulsa **Abrir en Blender** y en el panel vinculado elige
**Descargar y enfocar**. Se abre una copia local con la ejecución automática
de scripts desactivada. También puedes usar un modelo propio. Si la descarga
se interrumpió tras la entrega, envía otra solicitud desde la actividad.

Retirar el permiso impide nuevas descargas. Las copias ya descargadas siguen
en los equipos de los destinatarios. Para retirar el archivo del grupo,
elige **Solo selección** y guarda los permisos. La copia
de Documentos sigue siendo tuya.

### Importar únicamente las piezas compartidas (0.34.0)

1. En **Grupos del proyecto → Compartir grupo**, abre **Contenido para
   compartir** y elige **Piezas estáticas con materiales y texturas**. Para un grupo
   ya compartido, abre **Permisos** y elige la misma opción.
2. Marca **Importar piezas** para cada destinatario y confirma. Esto incluye
   **Usar**. El permiso de importación solo permite obtener la biblioteca de
   piezas. Si cambias al modelo completo, debes autorizar de nuevo a los
   destinatarios. **Solo selección** sigue siendo la opción predeterminada.
3. El destinatario pulsa **Importar en Blender** en la actividad. Con el
   complemento vinculado al mismo proyecto, abre el modelo de destino en
   modo Objeto y confirma **Importar y enfocar** antes de cinco minutos.
   Puede trabajar en un documento sin guardar.
4. Blender crea una colección **Lumora · nombre del grupo** en la escena
   activa, selecciona las piezas y las encuadra. Las piezas conservan sus
   coordenadas de origen. Si hay nombres repetidos, Blender añade un sufijo.
   Guarda el modelo de destino para conservar la colección.

Se usa el grupo guardado y la geometría del documento abierto en el fotograma
actual. La vista previa puede corresponder a otra versión. Las mallas, curvas,
superficies y textos compatibles se copian como mallas estáticas independientes.
Se incluyen materiales locales, nodos y texturas empaquetables. Quedan fuera
las escenas, los padres, las colecciones originales, los datos BIM privados
del objeto, los esqueletos y las animaciones. Revisa los materiales y el
contenido de las imágenes antes de enviar.

Guarda las imágenes editadas y corrige los archivos que falten. Los objetos
ausentes o ambiguos, las instancias, los materiales con referencias externas
o scripts y otros tipos incompatibles impiden crear el paquete. El límite de
la biblioteca es de 200 MB. La copia de las piezas se guarda en Documentos
del propietario. Para actualizarla, vuelve a empaquetarla desde **Permisos**.
Al sustituir la selección del grupo se desvincula la biblioteca anterior.
Retirar el permiso bloquea las descargas futuras. Las copias ya importadas
permanecen en los modelos de sus destinatarios.

### Piezas editables y personajes (0.35.0)

En **Contenido para compartir** elige **Piezas editables · BIM y animación**.
Concede **Usar** y el permiso de importar piezas a cada destinatario. Desde la
actividad se importan en una colección nueva. El complemento conserva las
mallas originales, materiales, texturas, propiedades personalizadas, datos BIM,
pesos, claves de forma, acciones y modificadores compatibles. Incluye los
esqueletos que deforman las piezas. El archivo IFC original queda fuera.

Revisa las propiedades antes de compartir, pueden incluir datos privados.
Incluye los padres y objetos de los que dependen los modificadores. Los
controladores, bibliotecas vinculadas, nodos de geometría, acciones con varios
slots y otros recursos incompatibles impiden empaquetar la selección. Puedes
elegir explícitamente la opción estática para enviar la forma evaluada.

En **Crear y modificar con IA**, activa el personaje y su esqueleto. Elige
una **Animación inicial** para crear cuatro segundos de movimiento desde el
fotograma activo. Los retratos con claves de forma también parpadean y sonríen.

Desde la versión **0.41.0**, selecciona el esqueleto generado por Lumora o una
de sus piezas. Abre **N → Lumora → Añadir movimiento**. Elige respiración, saludo,
presentación, asentimiento o una caminata de 1 a 20 segundos. Caminar en el sitio
conserva la posición y caminar hacia delante desplaza al personaje en su eje local −Y.
Cada movimiento empieza tras la última clave del cuerpo y el rostro, o en el
fotograma actual si está más adelante. Puedes encadenar gestos y deshacerlos.
Se requieren huesos en cuaterniones y acciones locales independientes sin pistas
NLA ni controladores. Abre el GLB en LumoraScene y pulsa **Movimientos** en la
línea de tiempo para ajustar el inicio y la velocidad de la toma completa.

Desde **0.42.0**, los movimientos que añadas con Lumora conservan sus intervalos
en el GLB al exportar el modelo, una familia o una escena. En **Modelos BIM**
puedes reproducir la secuencia completa o elegir un gesto en **Movimiento**.
El selector también reconoce las tomas de otros GLB. Una animación antigua sin
marcas se reproduce como una toma completa. Las marcas identifican los fotogramas
generados y no se desplazan si reorganizas manualmente las claves en Blender.

Selecciona la armadura o una pieza y pulsa **Crear estudio para selección**.
**Retrato** y **Neón** añaden un fondo curvo, tres luces y una cámara activa
en una colección editable de la escena actual. Puedes deshacer la operación.

En **0.45.0**, usa **Datos BIM → Interacción en Modelos BIM** en una malla
o un objeto vacío con hijos. Elige la hoja de la puerta cerrada sin el marco
y configura la bisagra o el sentido de deslizamiento. Para el ascensor,
selecciona la cabina con su piso, sin el hueco ni la estructura fija. Indica
las alturas en metros respecto al piso inicial de la cabina, por ejemplo
`-3,0,3.5,7`. Deja libre el hueco en cada losa. Las escaleras requieren
peldaños modelados. Exporta todo junto con el personaje en el mismo GLB.
En el recorrido pulsa **E** junto a una puerta o para llamar al ascensor.
Desde la cabina elige el destino. La escena puede seguir reproduciéndose.

Desde **0.44.0**, Lumora identifica también las articulaciones de los brazos
y las piernas al exportar un personaje generado con esqueleto, incluso sin
animaciones. Incluye el edificio y el personaje en el mismo GLB para recorrer
sus espacios. En **Modelos BIM**, selecciona una pieza del personaje y pulsa
**Controlar**. Usa WASD, Mayús para correr y arrastra el ratón para girar.
Esc termina el recorrido manual. Los pasos se calculan en el visor y el archivo
conserva la animación original.

Desde **0.43.0**, el GLB de un personaje animado creado con Lumora incluye
referencias de cadera y cabeza para la cámara de **Modelos BIM**. La altura
de los ojos se estima a partir de las proporciones del esqueleto. Puedes
seleccionar una pieza del personaje y cambiar de **Vista libre** a **Primera
persona** o **Tercera persona** sin modificar las cámaras de Blender.

### Intercambiar escenas con LumoraScene e historial de originales (0.36.0)

1. En el panel **Lumora** de Blender pulsa **LumoraScene**. Escribe un nombre
   y pulsa **Guardar nueva escena**. En el editor web también puedes empezar
   abriendo tu JSON y guardando la escena en la pestaña **Blender**.
2. Usa la misma cuenta, perfil y proyecto. Pulsa **Actualizar** en la otra
   aplicación y **Abrir GLB** para recibir la geometría visible, las cámaras,
   las luces y las animaciones compatibles con glTF. Blender crea otra escena
   en el archivo abierto. En el editor web puedes deshacer la sustitución.
3. Edita y pulsa **Subir versión**. Guarda el archivo de Blender para recordar
   el vínculo. Si alguien actualizó la escena desde otro equipo, puedes abrir
   la versión nueva o conservar tu trabajo con **Guardar copia**.

Cada guardado crea un GLB y un original privado en Documentos de LumoraCloud
(hasta 200 MB por archivo). Blender guarda una copia del **documento completo**,
con todas sus escenas, objetos ocultos, propiedades, modificadores y animaciones.
Guarda las imágenes editadas antes de subirlo. Revisa los avisos de recursos
externos que no pudieron empaquetarse. LumoraScene guarda el JSON del proyecto
con la línea de tiempo, los recorridos y los scripts.

En **Historial** elige la versión. **Abrir original .blend** cambia el documento
activo por una copia local nueva, con la ejecución automática de scripts desactivada.
Guarda tus cambios primero. **Abrir JSON** en LumoraScene sustituye el proyecto web.
Cada versión conserva el último original guardado desde cada aplicación y muestra
su número. Por ejemplo, si subes un .blend en v1 y un JSON en v2, abrir el .blend
recupera v1. Los cambios de v2 se pueden importar mediante su GLB. Los dos
originales se mantienen separados y las versiones antiguas que solo tenían GLB
siguen disponibles en ese formato. Para continuar desde una versión histórica
usa **Guardar copia**.

Actualiza el panel de herramientas, la API y LumoraScene. Aplica en orden las
migraciones 1790016000000 y 1790016100000 de Lumora antes de usar la API nueva.

### Actualizar solo algunos elementos (0.37.0)

1. Guarda una versión desde Blender con el complemento actualizado. En LumoraScene
   abre su GLB, edita el modelo y sube una versión a la misma escena.
2. En Blender, conserva abierto tu documento vinculado o recupera **Abrir original
   .blend**. Pulsa **Actualizar** y selecciona esa escena. Si quieres otra versión,
   elígela en **Historial**.
3. Pulsa **Comparar cambios**. Revisa los elementos nuevos, modificados y ausentes.
   La comparación utiliza la versión de origen, la versión entrante y el documento
   activo. Si abres el .blend v1 desde la ficha v3, la base de comparación es v1.
4. Filtra por nombre o tipo de cambio. Marca la transformación, la geometría y el
   material de cada malla que quieras actualizar. La selección en lote excluye
   conflictos y ocultaciones. Puedes resolver cada conflicto marcando el campo
   que prefieras traer de la otra versión.
5. Pulsa **Aplicar selección**. Las piezas nuevas compatibles se añaden como mallas
   independientes. Una pieza ausente puede ocultarse en el visor, sin borrarla.
   El cambio queda local hasta que pulses **Subir versión**, que guarda la escena
   completa. Si editaste el modelo durante la revisión o pasan diez minutos,
   vuelve a comparar.

Los identificadores de intercambio viajan con cada malla en los archivos nativos
y el GLB. No se emparejan piezas por nombre. Para escenas antiguas empieza por
guardar una versión con el complemento o editor actualizado y ábrela en la otra
aplicación. Las mallas sin identificador se omiten.

Las actualizaciones conservan los objetos locales, propiedades, modificadores y
animaciones. Los campos incompatibles quedan protegidos, por ejemplo geometría
con esqueleto o claves de forma, transformaciones animadas y materiales con varios
canales de asignación. Usa los originales para editar el rig, las pistas y los
recorridos. La comparación requiere la API y ambos clientes actualizados y usa
el historial existente de LumoraCloud.

### Vista previa 3D de cambios (0.38.0)

En **LumoraScene → Comparar cambios** aparece una vista temporal en el área
3D de Blender. El verde identifica las mallas agregadas, el ámbar las
modificadas y el rojo las ausentes en la versión entrante. Una ausencia también
puede deberse a que la pieza estaba oculta al exportar. La vista muestra las
piezas con diferencias que tienen identificador de intercambio.

- Gira y acerca con los controles habituales de Blender. Alterna entre **Local**,
  **Recibida** y **Superponer**. Ajusta **Mezcla** para ver ambas geometrías.
- Haz clic en una pieza, usa Mayús para sumar o quitar piezas y Ctrl para
  quitarlas. El contorno turquesa señala la selección. El nombre de cada fila
  permite centrar la vista en su pieza. Los filtros también actúan en el visor.
- Pulsa **Marcar cambios seguros de la selección 3D** y revisa las casillas.
  Los conflictos y la opción **Ocultar** requieren una elección manual.
  Solo **Aplicar selección** modifica el documento.
- **Ocultar vista 3D** recupera el encuadre original y conserva la revisión.
  **Cerrar comparación** descarta la selección pendiente. También puedes cerrar
  la vista desde la pestaña Lumora de Blender.

La vista usa geometría temporal y colores de revisión. En modelos densos
algunas piezas se representan mediante cajas y el panel indica la cantidad.
Si no hay una vista 3D disponible, puedes continuar con la lista. Elige los
materiales definitivos en la escena original.

### Resolver conflictos desde Blender (0.39.0)

En **LumoraScene → Comparar cambios**, selecciona una pieza o varias con
Mayús. Si hay conflictos editables, haz clic derecho en la vista previa en
modo Objeto. Las mismas opciones aparecen en la pestaña **Lumora** del visor
y en **Selección 3D** del panel web. Los tres controles comparten la revisión.

- **Local** conserva la edición actual. **Recibida** toma el valor de la
  versión indicada. **Pendiente** permite volver a decidir.
- Elige por transformación, geometría o material. **Todos los conflictos**
  cambia los campos en conflicto de la selección. Si se trata de una ausencia,
  elegir **Recibida** oculta la pieza sin borrarla. Para una incorporación
  recupera la malla. Las dependencias protegidas se excluyen.
- **Resolver conflictos del filtro** abarca las coincidencias de todas las
  páginas. En el filtro **Pendientes** solo completa campos aún sin decidir.
  **Conservar pendientes locales** hace lo mismo para toda la comparación.
- Revisa los contadores, marca por separado los cambios sin conflicto y pulsa
  **Aplicar selección**. Si todo queda local puedes cerrar sin aplicar.
  Las decisiones son temporales y se mantienen al ocultar la vista 3D. Se
  descartan al cerrar la comparación o caducar la revisión (10 minutos).
  Si cambia una decisión en Blender justo antes de aplicar, revisa la lista
  sincronizada y vuelve a confirmar.

El menú requiere el panel de LumoraNet actualizado y el complemento 0.39.0.
Las decisiones se procesan localmente. Publica una nueva versión cuando
quieras compartir el resultado en la biblioteca.

### Resultado combinado en 3D · 0.40.0

En **Comparar cambios**, abre **Resultado**. Se activa automáticamente si
hay conflictos editables. Elige por pieza o por lote la posición, la malla
y el material que quieres conservar. Al cambiar una decisión o marcar
un cambio seguro, el visor se actualiza conservando el encuadre. Activa
**Mostrar entorno** para ver también las mallas locales sin cambios.

Los campos pendientes conservan el valor local. Las piezas nuevas aparecen
al aceptar su incorporación y las ausentes se ocultan al aceptar ese cambio.
Puedes comparar con las vistas originales en cualquier momento. Solo
**Aplicar selección** modifica el modelo. La vista usa una iluminación de
estudio y muestras de las texturas disponibles. Los nodos complejos, los
modificadores sobre mallas sustituidas y las piezas que exceden el presupuesto
gráfico pueden verse simplificados.

## Color e iluminación del IFC en la versión 0.48.1

Las exportaciones nuevas guardan los colores y la transparencia por material y por cara, con o sin IfcOpenShell. En materiales con nodos se usa el color base de los sombreadores compatibles. Una imagen conectada directamente al color base y cargada en memoria se aproxima con un color medio. Para objetos sin material se usa el color del objeto. Un IFC anterior que solo contiene el nombre del material requiere una nueva exportación desde la escena con sus colores.

Al generar un IFC 4 desde mallas, las luces visibles se guardan como luminarias con posición, color y potencia. Las luces de área se aproximan mediante fuentes puntuales. Los visores pueden interpretar estos datos de forma distinta. El IFC no reproduce los nodos de sombreado, el entorno ni el render de Cycles o Eevee.

Para editar un IFC existente se conservan los estilos de Bonsai. En geometrías simples sin estilo se puede aplicar el color de un único material de Blender en la copia de exportación. En el flujo vinculado edita las luminarias como parte del proyecto IFC en Bonsai.

## Texturas IFC y planos de AutoCAD en 0.49.0

**Materiales**. Conecta el color de una imagen 2D al color base del material activo y comprueba las UV de la malla. Se admite el mapa UV de render o un nodo UV Map, con transformación estática opcional mediante Mapping. Al exportar las mallas a IFC4 se incluyen el PNG RGB de color base y las UV por esquina en IfcImageTexture e IfcIndexedTriangleTextureMap. Las texturas repetidas comparten una imagen. El límite es de 1024 píxeles en el lado mayor y 8 megapíxeles en conjunto. Para materiales procedurales, hornea primero el color base en una imagen. Las normales, los reflejos y el alfa por píxel no se hornean.

Los visores que descartan mapas UV, incluida la conversión a SVF2 cuando ocurre, disponen de una aproximación por zonas de color. La subdivisión se limita a la representación visual. Los elementos, identificadores y cantidades se mantienen. El visor local de Modelos BIM puede recuperar las imágenes completas de IFC de hasta 32 MiB y 200 000 triángulos texturizados. Las representaciones nativas de un proyecto Bonsai vinculado mantienen los materiales del IFC de origen.

**AutoCAD**. Usa Lumora para AutoCAD 2027 con el comando LUMORABLENDER. Guarda el plano o la selección como `.lumora-plan.json`. En el panel web de Blender entra en **Plano AutoCAD**, abre el archivo y revisa cada grupo resaltado por capa, tipo y bloque. Puedes pedir a la IA una propuesta por lotes de hasta 40 grupos. Solo se envían las instrucciones y resúmenes del grupo, sin coordenadas absolutas, atributos privados ni el dibujo completo. Revisa el número de solicitudes antes de empezar.

### Vanos y redes MEP en 0.50.0

1. Revisa la clase, el espesor o diámetro, la altura, el desfase vertical y la planta. Puedes aprovechar los ejes de muros emparejados, las medidas dinámicas de los bloques y un origen XY cercano para planos georreferenciados.
2. En cada grupo de puertas o ventanas, elige si el bloque se inserta por la jamba (predeterminado) o el centro. El desfase vertical fija la base del marco. Para instalaciones, indica el sistema si dos redes distintas comparten recorrido.
3. En **Vanos y redes MEP**, pulsa **Revisar uniones sin crear mallas**. Los dos procesos están activos de inicio. Ajusta la tolerancia de 1 a 100 mm (20 mm inicialmente). Pulsa un elemento del informe para ubicarlo en el plano. Los totales incluyen todo el plano y se muestran hasta 100 relaciones por lista.
4. Pulsa **Crear en Blender** en modo Objeto. Cada malla conserva su capa, clase IFC y datos CAD. Deja marcada **Actualizar al editar en Blender** para conservar las uniones activas en el archivo. Desmárcala si prefieres crear geometría estática.

**Muros.** Un tramo recto y horizontal de un eje o contorno puede alojar varios huecos. El marco debe caber en el tramo y su altura, estar dentro del espesor más la tolerancia y seguir su dirección con hasta 5 grados de diferencia. El corte atraviesa el espesor completo. Los marcos sin anfitrión claro, superpuestos o que vaciarían todo el tramo quedan para revisión. Consulta `CAD.Wall` en el marco y `CAD.Openings` en el muro.

**Instalaciones.** Se comprueban los extremos en 3D, los ramales en T y los accesorios, incluidas válvulas y codos. Para declarar tomas en bloques se admiten hasta 32 puntos en las capas `LUMORA_PORTS` o `MEP_PORTS` con Lumora para AutoCAD 0.52.0. En su ausencia se utiliza el punto de inserción. Se respetan los sistemas indicados en el panel o los atributos SYSTEM, SISTEMA, MEP_SYSTEM y MEP_SISTEMA. Un cruce interior entre dos líneas por sí solo no crea unión. Las redes de ductos y tuberías son independientes.

Consulta `CAD.MEP.Network`, `CAD.MEP.System`, `CAD.MEP.Neighbors` y `CAD.MEP.OpenEnds` en las propiedades de cada objeto. El IFC4 generado por Lumora conserva los huecos en la geometría y las conexiones mediante IfcDistributionPort e IfcRelConnectsPorts cuando se exportan ambos elementos. Los extremos libres incluyen posibles terminales de red. Esta lectura geométrica no calcula caudal ni sentido de flujo. Los parámetros de bloque se conservan como datos de origen, sin las restricciones dinámicas de AutoCAD.

### Actualización automática en Blender 0.51.0

- Tras mover, girar o redimensionar una puerta o ventana, se cierra el hueco previo y se mide el marco actual para abrir el nuevo vano. Puedes cambiarlo de muro dentro de la misma importación. Si el marco deja de caber o queda apartado del muro, el hueco anterior se cierra y aparece un aviso.
- Al mover tramos o accesorios se recalculan las redes, los vecinos, las tomas y los extremos libres según la tolerancia del plano. Un extremo separado queda libre. Con el ajuste de tramos desactivado, las tuberías y los ductos conservan sus dimensiones y trazado.
- La actualización ocurre tras una breve pausa, al salir del modo Edición, al deshacer o rehacer y antes de guardar o exportar con Lumora. Funciona aunque cierres el panel web. Mantén activo el complemento de Blender en el equipo donde edites el archivo.
- Selecciona un elemento y abre **N → Lumora → Plano AutoCAD** para consultar su muro o sus conexiones. **Recalcular uniones** fuerza la comprobación. En el panel web, **Actualizar informe** lee la última revisión de Blender. El dibujo de referencia sigue mostrando el plano de origen.
- Cada importación mantiene sus propias relaciones. La actualización respeta los materiales del objeto. Si se ha editado directamente la malla del muro, tiene mapas UV, datos por cara o está compartida, se conserva la malla y aparece un aviso. Se admiten marcos rectangulares verticales y muros rectos horizontales. Cambiar la topología de los anillos de un tramo o de un accesorio puede invalidar sus tomas.

**Plantas de versiones anteriores.** En modo Objeto, selecciona una pieza de la colección CAD original. Abre el mismo `.lumora-plan.json` en **Plano AutoCAD** con las mismas opciones y medidas. En **¿Ya creaste la planta?** pulsa **Vincular planta existente**. Se verifican la identidad del dibujo, los elementos y la geometría local antes de guardar las referencias. Se conservan los nombres y transformaciones de los objetos sin duplicarlos. Si cambiaste las mallas vinculables, la estructura de la colección o la lista de piezas, el complemento puede rechazar la vinculación para proteger tu trabajo. Guarda el .blend después de vincular.

### Ajuste de tramos al mover accesorios en Blender 0.52.0

En **Plano AutoCAD → Vanos y redes MEP**, deja activadas **Conectar tuberías, ductos y accesorios**, **Actualizar al editar en Blender** y **Ajustar tramos al mover accesorios**. Esta última opción está activa de forma predeterminada. Las plantas vinculadas en 0.51.0 recuperan las uniones al abrir el .blend con la versión nueva. Para plantas anteriores usa **Vincular planta existente**.

- Selecciona una válvula, codo o accesorio de tubería o de ducto. Al moverlo o girarlo, los extremos conectados siguen las tomas originales en 3D. Se conservan el diámetro o la sección rectangular, los extremos opuestos y las demás derivaciones. Las tomas explícitas de un mismo bloque se siguen por separado.
- Si mueves una derivación en T sobre un tramo recto, el ramal acompaña a la toma. Si la separas del eje, Lumora puede dividir el tramo en dos secciones del mismo objeto para conservar la continuidad. Se mantienen el objeto, sus materiales y su identificación BIM.
- Para desconectar un accesorio, selecciónalo y desactiva **N → Lumora → Ajustar tramos al mover** antes de desplazarlo. Acércalo a un tramo compatible dentro de la tolerancia para reconectar. Vuelve a activar la opción para que los tramos lo sigan en movimientos posteriores.
- Si desplazas directamente una tubería, se vuelve a comprobar su conectividad. Si un tramo tiene una malla compartida, cambios manuales, modificadores o claves de forma, Lumora protege la geometría. Tampoco fuerza una sección de longitud cero o dos posiciones incompatibles en un extremo. Revisa el aviso y los extremos libres en el panel.
- Guarda el .blend para continuar editando. En el IFC4 se exportan las mallas y pares de puertos actualizados. Para comprobar interferencias, activa el trazado del apartado siguiente.

### Trazado MEP en Blender 0.53.0

Selecciona uno o varios tramos de tubería o ducto de una planta vinculada en modo Objeto y abre **N → Lumora → Trazado MEP**. También puedes configurar **Trazado MEP del grupo** en **Plano AutoCAD** antes de crear o vincular la planta. Activa la conexión MEP y la actualización al editar. El modo inicial conserva las rutas existentes.

- **Solo comprobar interferencias** mantiene el recorrido. **Ortogonal** busca una ruta por los ejes mundiales con codos de 90° o desvíos a 45°. Prueba diferentes órdenes de ejes, pasos laterales y cambios de altura. Favorece el retorno al eje original junto al obstáculo. **Libre** conserva la forma actual y desactiva la búsqueda.
- **Separación** añade un margen en milímetros al perfil del tramo. En las tuberías, **Pendiente sanitaria** aplica una caída en porcentaje de la distancia horizontal desarrollada. Por ejemplo, el 2 % baja 2 cm por cada metro en planta. El inicio es el primer punto del trazado CAD. **Invertir sentido de caída** invierte esa dirección. Usa 0 para desactivar la pendiente.
- Los extremos conectados y las tomas intermedias mantienen su cota. Si las cotas impiden la pendiente solicitada, revisa el aviso y ajusta la posición de los accesorios. Los desvíos sanitarios se buscan en planta para mantener la caída. La configuración se guarda en el .blend y el trazado se recalcula al mover las piezas.
- Revisa las clases BIM y elevaciones de las mallas que servirán de obstáculos. La prueba 3D tiene en cuenta muros con sus vanos, vigas, columnas, losas y otras instalaciones de la escena. **Seleccionar interferencias** selecciona el tramo y los obstáculos visibles. En el panel web, **Actualizar informe** muestra los tramos revisados, los codos y las interferencias. **Revisar uniones sin crear mallas** solo comprueba el plano original.
- La búsqueda prueba un conjunto limitado de alternativas por tramo. Un aviso puede requerir ajustar la ruta, la separación o los puntos fijos. Los codos se integran por unión a inglete en la malla del tramo y conservan sus materiales e identidad BIM. En el IFC puedes consultar los ángulos, longitud, pendiente solicitada y separación en las propiedades CAD.MEP. La comprobación geométrica no certifica el cumplimiento normativo, el cálculo hidráulico ni los radios de fabricación.

### Piezas independientes en Blender 0.54.0

1. En una planta vinculada, termina el trazado y revisa las interferencias. Guarda una copia del .blend si deseas conservar el recorrido continuo.
2. En modo Objeto selecciona los tramos de una misma planta. En **N → Lumora → Generar piezas MEP**, elige el tipo de accesorio. Comprueba dimensiones, sentido del trazado y coeficientes en la documentación del fabricante.
3. Confirma para dividir los recorridos. La geometría se recorta en las caras de unión. Cada pieza tiene su propio objeto, material, propiedades BIM y tomas. Se seleccionan los accesorios nuevos. Puedes deshacer la operación con Ctrl+Z.
4. Mueve el accesorio para reajustar los tramos vecinos. Comprueba el alineamiento de las caras tras editar las piezas. Las conexiones siguen los centros de las tomas. Si el tramo tenía trazado activo pasa a **Solo comprobar interferencias** para conservar los cortes. En las piezas curvas se comprueba el cuerpo real. En los tramos rectos también se considera la separación solicitada.

| Pieza | Selección y dimensiones |
| --- | --- |
| Codo de tubería o ducto | Uno o varios recorridos con giros internos de 45° o 90°. Se generan arcos tangentes con secciones cada 5° o menos. |
| Manguito o válvula | Una o varias tuberías rectas. Indica la longitud y la posición porcentual desde el inicio. |
| Reducción concéntrica | Dos tuberías rectas colineales unidas por un extremo y de diámetros distintos. |
| T igual | Dos tuberías rectas del mismo diámetro. El ramal debe terminar perpendicularmente en el interior de la principal. |

Para los codos puedes usar **Serie LR por DN** con referencias de DN 25 a DN 300. Se comprueba el diámetro exterior con un margen de 0,5 mm. Las series 1 D, 1,5 D, 3 D y 5 D permiten indicar la dimensión nominal. El valor 0 toma la sección geométrica en el plano de giro. Para reproducir una ficha concreta usa **Ficha del fabricante** e introduce el radio al eje en milímetros. La distancia de tangencia es R × tan(ángulo / 2). Si el radio invade una toma o no deja suficiente tramo recto, corrige la geometría o selecciona otra pieza. La herramienta conserva el radio pedido.

Los cuerpos son representaciones BIM macizas. Los radios y coeficientes propuestos son referencias de diseño. Confirma diámetros, espesores, tolerancias, extremos y longitud de montaje con el proveedor. Los codos, T, manguitos y reducciones se exportan como IfcPipeFitting o IfcDuctFitting y las válvulas como IfcValve. Exporta todos los elementos visibles de la red para conservar ambos lados de cada conexión.

### Validar una red de tuberías

- Selecciona las tuberías que comparten servicio y sección. Configura **Datos hidráulicos** por lote. Indica el diámetro interior real en milímetros, incluso cuando ya se conoce el exterior. Repite por grupo. Cambiar el servicio borra las condiciones de extremo de esas tuberías.
- Selecciona una tubería y abre **Condiciones de los extremos**. Identifica el inicio y el fin por sus coordenadas XYZ en metros. En cada red define una alimentación a presión o una descarga sanitaria. Define el caudal en L/s en los otros terminales o marca los cierres. Mantén los extremos interiores sin asignar. Se admite una condición por nodo.
- Para agua a presión, indica la pérdida local K de cada accesorio según su ficha técnica. El valor inicial de generación es provisional. K se refiere al diámetro interior menor en una transición y se aplica por brazo en las T. En símbolos de una sola toma que actúan como terminal sin resistencia utiliza K igual a 0. Genera los codos para incluir sus pérdidas.
- Pulsa **Validar red hidráulica** para recalcular la planta y seleccionar las piezas visibles con avisos. El panel muestra valores por elemento, incluidos los máximos de caudal y velocidad, la presión mínima o la capacidad sanitaria. Los resultados se actualizan al mover piezas, guardar o exportar y quedan en las propiedades CAD.Hydraulic. En el panel web pulsa **Actualizar informe → Piezas MEP e hidráulica**. Las primeras 100 filas dan prioridad a los avisos.
- Si faltan condiciones, hay puertos incompatibles o el cálculo no converge, revisa los avisos. Los resultados anteriores se retiran de las piezas afectadas.

**Agua a presión.** Modelo estacionario con una alimentación por red, demandas simultáneas fijas y agua a 20 °C. Se aplica continuidad en nodos, Darcy-Weisbach en tramos y K × v²/(2g) en accesorios. La carga piezométrica incluye la elevación. El factor de Darcy usa 64/Re en régimen laminar, Swamee–Jain en turbulento e interpolación con aviso en transición. Se equilibran hasta 64 lazos independientes con correcciones iterativas de caudal. Se comprueban la presión mínima y el límite de velocidad configurados. Quedan fuera bombas, transitorios y regulación dinámica de válvulas.

**Saneamiento.** Se suman aportes hacia una descarga en una red ramificada y se comprueba cada pendiente real. Manning a superficie libre calcula la capacidad de la sección circular al llenado máximo indicado y estima el tirante normal al caudal de diseño. Se revisan contrapendiente, pendiente mínima, velocidad y capacidad. Las bajantes verticales y los anillos sanitarios generan avisos. El cálculo no simula remansos, pérdidas locales de saneamiento ni flujo a presión en tuberías sobrecargadas.

Los resultados sirven para revisar el modelo. Ajusta los parámetros a la normativa aplicable y valida el dimensionamiento antes de construir.
