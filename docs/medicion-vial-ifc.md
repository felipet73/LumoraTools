# Del corredor a la planilla · 0.247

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

## Mediciones parciales por abscisa · Blender 0.247 y Planillas

En **Presupuestos** guarda las mediciones de todo el rubro con los tramos del IFC. En **Planificación** conserva las fechas por rubro o actividad. La abscisa ejecutada se declara en **Planillas → Sustentar → Memoria de cálculo → Tramos viales**. La simulación del cronograma no consume saldo.

1. Elige la medición de origen. Indica el inicio y fin en metros o en formato kilométrico, por ejemplo 1+002,500. Puedes atravesar varias secciones consecutivas del mismo concepto, corredor y región. Las discontinuidades deben revisarse en tramos separados.
2. Ajusta el paso de dibujo. Se incluyen las dos abscisas de corte, los cambios de sección y los perfiles intermedios. El paso no altera las cantidades. Revisa las áreas, el acumulado anterior, la cantidad del período y el saldo respecto de la cantidad contractual vigente y su precio unitario.
3. Agrega el resultado a la memoria. Cada parte conserva la referencia a su medición original, los límites, la versión y los datos del cálculo. Descarga el CSV o adjúntalo como evidencia si tienes acceso a Archivos. Conserva este respaldo para consultar los perfiles aunque cambie el IFC.
4. Para corregir un parcial, retira la fila de la memoria editable y vuelve a medir. Revisa también los adjuntos existentes. Al repetir un intervalo solo se proponen los huecos sin planillar. Las planillas anuladas se excluyen. Si los cobros anteriores solo indican porcentajes, concilia su ubicación antes de usar abscisas en esa medición. Los controles de solape se aplican en el editor a partir de las planillas cargadas. Actualiza los datos antes de trabajar sobre el mismo rubro desde varias sesiones.

### Criterios

- Para cada capa se interpola el área entre las secciones originales A y B. La cantidad parcial entre x e y es (y − x) × (A(x) + A(y)) / 2. Las diferencias de cantidades acumuladas redondeadas en los límites evitan sumar centésimas en cada corte.
- Para longitud, pintura por factor y otros conceptos uniformes se usa la fracción longitudinal del intervalo. Las cunetas regeneradas con 0.247 aportan la superficie desarrollada de cada panel entre estaciones. Dentro del panel se prorratea por longitud y se conserva el factor de espesor cuando corresponde.
- Los puntos aislados y las piezas sin intervalo válido conservan el flujo por pieza o porcentaje. No se infiere la posición de un trabajo a partir de su fecha o porcentaje.
- Caso de control de Base en Capas-R1. Entre 1+002 y 1+015 corresponden 7,20 y 4,50 m³. Si el contrato contempla 18 m³ y no hay otros cobros, quedan 6,30 m³. Un pedido posterior de 1+012 a 1+020 solo incorpora los 4,50 m³ entre 1+015 y 1+020.

### Ubicar una medición manual en el IFC (Blender 0.249)

Al exportar el corredor o una cuneta panelizada, el IFC conserva tres puntos de cada sección (extremos y referencia intermedia) en las coordenadas locales de la malla, en metros. Las cotas de levantamiento siguen en los perfiles. La guía de selección interpola esos puntos entre estaciones. La cuantificación usa las áreas y factores originales de Presupuestos.

1. Exporta el IFC y vincula sus mediciones a los rubros en Presupuestos. En archivos anteriores a 0.249 actualiza la medición desde el nuevo IFC para incorporar las referencias. Conserva los respaldos de las versiones ya planilladas.
2. En Planillas abre la memoria del rubro, digita una medición manual y pulsa **Ubicar en 3D**. Elige el tramo, marca la primera y última franja y ajusta las abscisas exactas.
3. Revisa los solapes y el saldo propuesto. Confirma la sustitución de la fila por los tramos libres y guarda el borrador. El servidor vuelve a revisar las reservas al guardar. Si otra persona reservó el mismo tramo, revisa el nuevo saldo antes de confirmar de nuevo.

Los elementos puntuales o sin coordenadas de sección no permiten selección por franjas. Se respetan los flujos de cantidades por pieza y la entrada por abscisas donde corresponda.

### Tuberías por metro lineal (Blender 0.250)

Para redes de gravedad y presión, alcantarillas tubulares, bajantes y subdrenes, la longitud instalada es la suma de las distancias 3D del eje. Cada conducto empieza en 0+000. El PK de cruce de la vía se conserva por separado cuando está disponible. Los cabezales, pozos y accesorios no suman longitud de tubería. Comprueba el diámetro modelado contra el diámetro nominal y la ficha del proveedor.

En Presupuestos indica el largo físico del tubo y el encaje que se consume por unión para cada diámetro. Si se usa longitud útil ya descontada, ingresa encaje cero. Para N tubos de largo L con encaje e, la cobertura es N × L − (N − 1) × e. La estimación reserva tramos comerciales completos independientes por eje. Revisa cortes aprovechables, accesorios y piezas especiales con el proveedor. Solo los metros instalados se trasladan al saldo contractual en Planillas.

Para un conducto de planchas atornilladas tipo ARMCO usa el modo de anillos con los datos de la ficha de montaje. El largo y el traslape determinan la cobertura por anillo. La ficha establece las planchas por anillo, los pernos de las juntas longitudinales por anillo completo y los pernos adicionales de cada junta transversal entre anillos. Cuenta los pernos de las intersecciones una sola vez. El consumo de planchas y pernos no se suma a los metros certificados. Las piezas de extremo especiales o los cambios de sección requieren despiece específico.
