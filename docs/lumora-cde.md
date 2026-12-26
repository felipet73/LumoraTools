# Lumora como entorno común de datos

Lumora administra el contexto, proyecto, participantes, revisiones, actividades y permisos. Los conectores editan representaciones de la misma información. Los originales se conservan. Los derivados sirven para consultar, coordinar o intercambiar. Esta guía distingue las funciones disponibles de los requisitos para cerrar el flujo en Lumora.

## Entrega 0.128

- En el editor de familias de Revit abre tu RFA y pulsa **Lumora → Datos y licencia de familia**. Confirma los parámetros faltantes y completa **Fabricante**, **Derecho de Autor** y **Tipo de Licencia** en **Tipos de familia**. Guarda y vuelve a cargar la familia. Se conservan las definiciones y valores existentes. Una licencia vacía queda pendiente de revisión.
- La exportación IFC de **Lumora en Revit** agrega el conjunto de propiedades `Lumora_Revit` a las instancias reconocidas por su GlobalId. Contiene `Categoria`, `Familia`, `Tipo`, `Fabricante`, `Derecho de Autor` y `Tipo de Licencia`. Los nombres de la familia y del tipo proceden del modelo. Se respeta el idioma del valor de categoría. Los vínculos, los elementos descompuestos y las identidades ambiguas requieren revisión. La orden de exportación propia de Autodesk sigue su configuración habitual.
- Para el recorrido por Blender, instala ambos complementos y actualiza las piezas desde Revit una vez. En un IFC nuevo, los dos exportadores de Lumora emplean las mismas identidades del proyecto, edificio, niveles y objetos. Las copias reciben otra identidad. Guarda el .blend tras exportar para conservar los identificadores generados. Al actualizar una copia de un IFC con Bonsai se respetan los objetos existentes del IFC. Un nivel local renombrado recibe otra clave de nivel.
- El GLB del modelo lleva `Lumora.IfcProject` en la escena y `GlobalId`, `lumoraClass`, `lumoraLevel` y los campos `Lumora_Revit.*` en cada nodo aplicable. Los GLB de selección destinados a publicar familias mantienen la exclusión de datos privados del proyecto. La licencia comercial de la biblioteca se asigna por separado.
- Para probarlo ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_ifc_identity.py`. Comprueba en un RVT de prueba una familia propia con dos tipos, exporta por Lumora, abre el IFC en Modelos BIM y compara los seis campos con Revit. Repite tras mover la instancia y tras duplicarla. El objeto movido debe conservar su identidad y el duplicado debe ser distinto.

## Trabajo pendiente por aplicación

| Destino | Base disponible | Siguiente comprobación de extremo a extremo |
| --- | --- | --- |
| LumoraCloud y Actividades | Archivos, contexto, proyectos y permisos de grupos | Registrar una entrega con sus originales y derivados. Abrir la misma revisión desde la actividad con cada rol permitido y comprobar que una revocación impide descargarla. |
| Modelos BIM | Lectura de IFC y GLB, consulta de propiedades | Resolver la selección por modelo y GlobalId en las dos representaciones. Conservar también las claves de Revit, IFC y Autodesk por revisión. |
| Presupuesto y Planificación | Flujos de modelo y cantidades | Vincular elemento, medición, rubro y tarea. Al mover una puerta conservar las asignaciones. Al dividir un tubo mostrar el origen y los nuevos tramos y codos. Revisar las cantidades antes de consolidar el cambio. |
| Interiorismo | Importación IFC/GLB, catálogo, permisos de uso, precio y condiciones | Insertar la representación compatible y registrar qué familia, tipo, versión y licencia usa cada instancia. Mantener los originales de autor bajo control de acceso. |
| Lumora Scene | Lectura de escenas GLB y herramientas IFC | Abrir la revisión y devolver una propuesta con su JSON, cámaras, animaciones y referencias. Para modelar plantas completas harán falta ejes, niveles, restricciones, vistas y láminas asociados a los elementos. |

## Prioridad para la biblioteca de familias

1. Una ficha privada del autor por familia, con versiones y tipos. Separar autor, titular de derechos, fabricante, editor, organización y participante que sube el archivo. Evitar inferir la autoría a partir del usuario que exporta.
2. Admitir RVT solo, RVT con IFC y GLB. Una familia cargable de Revit se edita como RFA. Conservar también ese original cuando esté disponible. Permitir generar un IFC por tipo desde una instancia aislada en una copia de trabajo y cargarlo junto al original. Mostrar y confirmar el contenido antes de publicar para evitar revelar el proyecto o elementos vinculados.
3. Verificar archivos, derechos de redistribución y términos antes de ofrecer la ficha. Reutilizar clasificación, visibilidad privada, acceso gratuito o de pago y adquisición existentes. Guardar precio, moneda, texto, versión de licencia y alcance autorizado por formato. Una compra de uso visual puede excluir los archivos fuente.
4. Guardar en Lumora la revisión origen, el identificador de archivo y la versión de cada representación. Las claves del modelo identifican ocurrencias, no pagos ni permisos. Autorizar en el servidor cada apertura, descarga e importación. Evitar enlaces permanentes a archivos privados.

## Criterio de cierre para futuros cambios

Cada flujo debe demostrar, con un proyecto y dos participantes de permisos distintos, que se puede guardar en Lumora, reabrir en el módulo compatible y localizar los mismos elementos. La actividad debe registrar actor, organización, participantes autorizados, fecha, aplicación de origen, revisión anterior y nueva, elementos afectados y decisión. Una repetición del mismo envío debe reutilizar la entrega. La revocación debe aplicarse incluso a enlaces anteriores.

Conforme al BEP de cada proyecto, definir coordenadas, unidades, nomenclatura, requisitos de información, responsables, formatos y tolerancias. Diferenciar el cambio local, la revisión compartida, la publicación autorizada y el archivo. Revisar las propuestas de IA y las incidencias de coordinación antes de emitir entregables. Estas son recomendaciones de implementación basadas en los capítulos de BEP, Nomenclatura y Norma BIM del material de BIM Forum Ecuador. Queda validar el cumplimiento contractual y normativo de cada proyecto.
