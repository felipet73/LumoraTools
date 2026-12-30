# Del corredor a la planilla · 0.246

## IFC de Blender

Importa y aplica el corredor de Civil 3D en Blender. Conserva las secciones originales con Top, Datum y áreas por código de material. Para incluir obras físicas, genéralas en la escena. Mantén visibles las piezas a medir y usa **Crear IFC** para guardar en Archivos de Lumora. Un IFC anterior que carezca de la memoria necesita otra exportación. Al actualizar conserva el vínculo al archivo.

El complemento añade a cada objeto compatible la propiedad de texto `Lumora_Propiedades.VialDatos` con JSON codificado por porcentaje. Incluye origen, revisión, huella cuando existe, secciones acotadas en metros y cantidades de referencia. Se conserva el GlobalId del producto. También funciona con el exportador STEP incluido. El dato acompaña el modelo, sin crear rubros ni planillas.

## Presupuestos y Mediciones

1. Vincula el IFC de Archivos al presupuesto y selecciona el rubro y las piezas en la vista IFC. Abre **Vías · Secciones y cantidades** en Mediciones.
2. Elige el código de la capa o la obra. Revisa el tramo, las unidades y la sección. Elige el intervalo de dibujo en metros. Las secciones intermedias son interpoladas entre perfiles consecutivos de la misma región. El paso gráfico conserva los extremos y la cantidad del tramo original.
3. Aplica uno o varios tramos al rubro. Guarda el presupuesto. La memoria conserva GlobalId, versión de archivo, método, cantidad, abscisas y los dos perfiles si existen. Un tramo repetido actualiza la fila de la medición. Revisa los cambios de identificación, tramos solapados o ediciones manuales antes de reemplazar cantidades. Si se retiró un tramo, concilia su medición anterior expresamente.

| Rubro | Base de la medición |
|---|---|
| Mejoramiento, subbase, base, carpeta asfáltica | m³ por código, promedio de las dos áreas por distancia entre progresivas. Las capas requieren áreas válidas en los dos extremos. No sumes el sólido completo a sus capas. |
| Tuberías de hormigón o metal corrugado, alcantarillas y bajantes | m de eje por pieza. Elige el rubro que corresponde al material, diámetro y clase de la especificación. |
| Hormigón de drenaje, muros y puentes | m³ de piezas cerradas del modelo físico. Revisar intersecciones entre sólidos y descontar duplicados geométricos. |
| Armado de puente | kg según ejes nominales de las barras visibles, sección circular y 7.850 kg/m³. Los cercos cerrados generados usan Ø10. No incluye desperdicio ni traslapes adicionales. |
| Cunetas | m² de superficie desarrollada o m³ al indicar espesor uniforme en metros. |
| Pintura y señalización | Longitud de eje por ancho efectivo o por unidades por metro. Son estimaciones. Usar el inventario real para certificar unidades ejecutadas. |

Para una señal, pintura u otra pieza de malla individual se puede declarar en Blender `Lumora.RubroVial`, `Lumora.CantidadVial`, `Lumora.UnidadVial` y opcionalmente `Lumora.Desde` y `Lumora.Hasta` en metros. Esta declaración tiene prioridad sobre el cálculo automático. Las áreas faltantes, los cambios locales no recalculados y los sólidos abiertos requieren revisión.

## Planificación

Vincula la versión guardada del presupuesto, asigna las fechas de ejecución por rubro o por actividad y sus mediciones. En **Avance BIM 4D → Simulación → Planificado → Avance vial por abscisa**, elige presupuesto y tramo. El avance lineal en días calendario es una simulación. El recorrido en perspectiva usa los perfiles del corredor. Las asignaciones ambiguas requieren revisión. Si cambia el presupuesto sincroniza su versión en Planificación.

## Planillas

Abre el rubro en Planillas y consulta sus mediciones de Presupuestos. En **Tramos viales** revisa las secciones y el porcentaje ya planillado. Introduce el porcentaje del total ejecutado que corresponde al período y agrega la medición a la memoria. El vínculo a la medición y las reglas de saldo son los de Planillas. La fecha simulada en el cronograma no acredita ejecución ni genera cobros.

## Prueba de referencia

En `tests/coordination/Capas-R1.xml` los dos tramos del corredor entre 1+000 y 1+020 aportan 18 m³ de Base, 24 m³ de Subbase y 6 m³ de Pave1. Un paso de 5 m permite revisar cada sección intermedia. Repetir la medición de Base debe conservar los dos identificadores y los 18 m³. Con un 40 % previo de un tramo de 9 m³ queda un máximo del 60 %, equivalente a 5,40 m³.
