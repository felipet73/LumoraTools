# Clotoides, sobreanchos y camión de diseño · CIV-02 · 0.223

En Lumora para Blender abre **Terreno y CAD 3D**, compara la obra lineal de Civil 3D y elige el TIN. En la optimización de rasante activa **Criterios NEVI-12 → Peraltes automáticos → Sobreancho y camión rígido**. Usa dos carriles, uno por sentido, y confirma la clase vial, las dimensiones del vehículo, el giro máximo y la holgura. Los valores iniciales son ilustrativos.

## Preparar el eje

- En Civil 3D incluye secciones normales al eje en las cuatro tangencias recta–clotoide, clotoide–círculo, círculo–clotoide y clotoide–recta. Debe existir al menos un intervalo completamente circular. Para una curva circular simple incluye el PC y el PT. Conserva tangentes suficientes en ambos extremos de la región.
- Exporta con **LUMORAOBRALINEAL**. Top y Datum deben representar la misma calzada de ancho inicial constante, con los bordes coincidentes en planta. Excluye bermas y medianas. Incluye el terreno y deja espacio transversal suficiente para los taludes de la alternativa.
- Se infiere la curvatura a partir de las normales de las secciones y sus progresivas. Se recuperan la longitud y el parámetro A = √(R L) de cada espiral, admitiendo entrada y salida de distinta longitud. La curvatura cambia linealmente con la distancia. Blender integra la dirección por cuadratura de Gauss y el lector de Civil 3D comprueba las coordenadas con Simpson. Se requiere cierre dentro de 5 mm. La propuesta conserva el eje de origen. Un arco circular simple permanece circular. Si el eje tiene radios compuestos, espirales sin círculo intermedio o tangencias ausentes, se solicita revisar su definición.
- Se distribuye el peralte sobre cada clotoide y se retira el bombeo antes de ella. Si falta longitud para el desarrollo mínimo calculado con el ancho ampliado, se identifica el problema para modificar el eje en Civil 3D. Se mantienen los [controles de radio, peralte y drenaje](peraltes.md).

## Criterios del sobreancho

Referencia del MTOP de Ecuador, [NEVI-12, volumen 2A, 2013](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf), apartados 2A.106, 2A.204.2.5 y 2A.311.6.

- La tabla 2A.204-09 de la página 141 proporciona metros adicionales por calzada en C1, C2 y C3. Se emplea la fila del radio tabulado inmediato inferior y la columna de la velocidad exacta entre 50 y 90 km/h. Los datos compartidos en road_widen.json están en decímetros. Una celda vacía, un radio fuera del intervalo o 40 km/h exigen un mínimo positivo del proyecto para aceptar el estudio. El informe distingue una excepción manual de un cero de tabla.
- En curvas circulares simples se amplía el interior. Con espirales se reparte por mitades. La ampliación crece y decrece linealmente durante las transiciones. Para un círculo sin espirales se reservan al menos 30 m si hay ampliación, además del control por peralte. Se conserva el espesor vertical y se repiten la integración de tierras, el costo y la planificación.
- El ancho propuesto es el mayor del valor tabulado, el mínimo declarado y una estimación adicional de la envolvente en régimen circular. Para esta última se toma el radio de la trayectoria interior conservadora, se descuenta la batalla por geometría de giro y se considera el vuelo delantero. Se reserva la holgura a cada lado y se redondea hacia arriba por décimas de metro. La comprobación posterior de trayectoria puede exigir mayor espacio.
- El barrido geométrico independiente por sentido sigue el centro de cada carril con el eje delantero. El modelo cinemático de bicicleta integra la orientación de un camión rígido sin deslizamiento. Muestrea cada 0,50 m o menos y verifica ambos costados de la carrocería a intervalos máximos de 1 m contra el borde y la divisoria. El volante se caracteriza por el ángulo equivalente de las ruedas directrices. La holgura es lateral en planta. Un valor negativo representa invasión. Los puntos fuera del terreno longitudinal estudiado quedan sin comprobar. Añade tangentes antes y después para cubrir el vehículo completo.
- Al dibujar el JSON de masas en Blender se generan la alternativa de calzada y una guía independiente con ambas trayectorias delanteras y los contornos en las posiciones de menor holgura. Los contornos son referencias horizontales en planta. El barrido se mantiene separado del volumen de la obra. Las ediciones locales de las guías se respetan.

## Asignar objetivos en Civil 3D 2027

1. Usa un dibujo de prueba con una sola región en la línea base. Prepara subensamblajes de carril con nombres inequívocos como **Lumora Izq** y **Lumora Der**, objetivos de elevación vacíos y, cuando se necesite ampliar, también objetivos de ancho vacíos compatibles con polilíneas 3D.
2. Ejecuta **LUMORARASANTE** con el JSON de ese DWG y confirma la creación del perfil central y los perfiles de borde. El comando vuelve a comprobar las secciones del dibujo, la geometría, la tabla, las cotas y la coherencia del informe de barrido calculado por Blender.
3. Revisa los destinos propuestos en la línea de comandos y confirma por separado si quieres asignarlos al corredor. Se asignan los perfiles y, para el sobreancho, guías de desplazamiento obtenidas del alineamiento mediante PointLocation. Se reconstruye y se cotejan los anchos y las cotas en las secciones resultantes con tolerancia de 1 cm. Si hay objetivos ya ocupados, falta una API o falla la comprobación, se conservan los perfiles alternativos y el corredor original. Revisa el resultado antes de exportar una nueva revisión.

## Validación pendiente

Flujo preliminar de ingeniería. Confirmar en un DWG real la compatibilidad de los objetivos y el comportamiento de los subensamblajes instalados. Se requiere contraste con el vehículo del proyecto y una herramienta de barrido de referencia. Quedan fuera el rediseño de tangentes para introducir espirales nuevas, articulados, remolques, maniobras en reversa, vuelco, peralte dinámico y gálibos verticales.
