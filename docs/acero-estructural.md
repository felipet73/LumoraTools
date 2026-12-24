# Prediseño en acero desde Blender

## Probar el flujo

1. En modo Objeto abre **N → Lumora → Estructuras → Acero → Cálculo de acero · NEC / AISC**. Inserta el ejemplo de 6 m de luz y 3 m de altura. El complemento selecciona los tres perfiles y deja activa la viga.
2. Elige A36 o A572 Gr. 50. En **Cargas y apoyos** sustituye las cargas ilustrativas. Para usar el sismo estático selecciona el sistema de acero sin arriostramiento, el sitio, el suelo y un factor R justificado por el proyectista. Los datos del eje X corresponden al plano analizado.
3. En **Unión y estabilidad** define K por eje, Lb y la sección de corte x/L del perfil activo. El origen es el extremo de menor coordenada en el plano local, o el inferior de la columna. El eje horizontal sigue la primera viga por nombre. Revisa el factor de palanca. **Verificar** utiliza las dimensiones actuales, el espesor de las dos placas, el diámetro, las filas y el filete de extremo elegidos.
4. **Dimensionar** ensaya 15 perfiles I armados de planchas, agrupados en vigas y columnas. Reanaliza el conjunto por cada cambio de serie y busca una unión para la pieza activa. No garantiza un óptimo de coste. Cuando agota la serie muestra las comprobaciones fuera de rango y bloquea la aplicación. Si la geometría resulta incompatible se informa el error.
5. **Ver unión en otra escena** crea una copia ilustrativa con tres cámaras. En **Acero estructural · Perfiles y uniones** elige **Unión completa**, **Rosca y filete** o **Placas de extremo** y renderiza con F12. El detalle conserva la revisión de origen. Los cambios posteriores requieren generar otro detalle.
6. Vuelve a la escena original con el selector de Blender. Mantén la selección y el elemento activo para **Aplicar y recalcular**. Se actualizan mallas de perfiles y parámetros del empalme. La escena de detalle permanece separada. Una diferencia entre la propuesta y el recálculo revierte la operación.
7. **Guardar memoria PDF** vuelve a resolver el pórtico. Guarda el archivo de Blender para conservar los datos. En el vínculo estructural de Lumora pulsa **Comprobar Blender y API** y **Descargar memoria de acero estructural · PDF**. Si el modelo o sus ajustes cambiaron debes recalcular y renovar la comprobación. La memoria se genera en Blender y no requiere una licencia CSI.

Para una selección propia usa entre 1 y 80 perfiles I de **Acero estructural · Perfiles y uniones**, con ejes concurrentes y almas coplanarias. Divide los tramos en los nudos. Se admiten vigas horizontales y columnas verticales sin deformaciones ni escalas aplicadas. Se excluyen del cálculo de hormigón. La escena de puente animado, sus arcos y péndolas son ejemplos gráficos independientes.

## Hipótesis del modelo

- Unidades internas en mm, N y MPa. E = 200 000 MPa, G = 77 200 MPa, densidad de 7 850 kg/m³. Para A36 se usan Fy/Fu = 248/400 MPa y para A572 Gr. 50 se usan 345/450 MPa. Confirmar espesor, certificados y disponibilidad de las planchas.
- Modelo elástico de Euler–Bernoulli con tres grados de libertad por nudo, uniones rígidas y bases empotradas. Una viga aislada se analiza con articulación y rodillo, W y E nulos y sismo automático apagado. P–Delta global por rigidez de cuerda en compresión con tope de 24 iteraciones. Los mecanismos y casos sin convergencia interrumpen el cálculo.
- NEC-SE-CG §3.4. Trece casos de resistencia con ambos sentidos de viento y sismo por separado. D adicional, L, cubierta, granizo y lluvia son cargas lineales uniformes en **todas** las vigas. El peso propio de perfiles se actualiza automáticamente. Incluye otras masas permanentes en D. No se modelan áreas tributarias distintas por planta ni patrones variables. La flecha relativa D+L se muestrea en 65 posiciones.
- W y E manuales son fuerzas totales en el plano, repartidas proporcionalmente a la altura y entre los nudos de viga de cada nivel. El método estático opcional de NEC-SE-DS se limita a pórticos regulares de acero sin arriostramiento. Usa pesos tributarios de las vigas y media columna en cada extremo libre, con 25 % de L para bodegas. Recalcula masa y distribución por piso. La deriva de cada columna se aproxima con 0,75 R por la deriva elástica de E, con referencia del 2 %. Confirmar aplicabilidad del método y de R.
- La memoria separa las verificaciones geométricas de la utilización por esfuerzos y servicio. Un límite geométrico incumplido también bloquea el cambio. Las razones se comparan antes del redondeo.

## Controles parciales

La NEC-SE-AC 2015 remite a AISC 360-10. Se utiliza LRFD. El cortante G2 compara además el límite de AISC 360-16. Hay que verificar la edición exigida para el proyecto.

| Parte | Cálculo y alcance |
| --- | --- |
| Sección I doblemente simétrica | B4.1, propiedades de la sección bruta y constantes torsionales aproximadas de pared delgada. Se exigen alas y alma compactas en flexión y no esbeltas en compresión. Con sismo, tabla 4 de NEC-SE-AC para ala y alma con Ca de la compresión máxima, sin relajaciones. |
| Perfil | D2, E3 y E4 con longitudes efectivas por eje. F2 en eje fuerte con Cb = 1 y Lb igual al tramo si se introduce cero. G2 sin rigidizadores transversales. H1 usa axil y momento concurrentes en extremos, el punto indicado y el extremo interior del diagrama de momentos. |
| Alma y alas | Doble filete longitudinal por flujo de corte VQ/I. Cateto manual o automático. Se consideran los límites de tamaño, metal base y aporte E70. |
| Empalme | Una sola sección del perfil activo, con dos placas simétricas. La fila exterior toma la tracción de ala amplificada por palanca. No se acredita compresión favorable. Se comprueban por separado las soldaduras perfil–placa y la transmisión entre placas por pernos. |
| Pernos | A325M en un plano de corte con rosca incluida. Dos columnas y 4, 6 u 8 filas. Agujeros estándar, separación, bordes, J3.6, J3.7 y J3.10. Se exige pretensión de tabla J3.1M y se contrasta además deslizamiento en clase A, sin rellenos, con coeficiente 0,30 y Du = 1,13. Se descuenta la mayor tracción por perno en cada combinación. Confirmar superficies, pretensión instalada e inspección. |
| Placas y filetes | Corte bruto y neto, trayectorias simplificadas de bloque J4 y franja local en voladizo para flexión de placa. J2 en alma y alas con longitudes reducidas y mínimos conservadores. El factor de palanca es una hipótesis de entrada. |

**Alcance profesional.** Esto no acredita el cumplimiento integral de la NEC ni de AISC. Se requiere verificar estabilidad y reducción de rigidez según capítulo C, imperfecciones, segundo orden local, arriostramientos, torsión, acción fuera del plano y análisis sísmico del edificio. El empalme no está precalificado. Faltan la justificación por capacidad del sistema sismorresistente, ductilidad, zonas protegidas, soldaduras críticas, rotación, mecanismos de fluencia, efecto palanca detallado, fatiga, especificación del procedimiento de soldadura e inspección. El resto de los nudos, apoyos y cimentaciones requieren diseño independiente. El render representa dimensiones nominales para revisión visual.

## Referencias y pruebas

- [NEC-SE-CG](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/1.-NEC-SE-CG-Cargas-No-Sismicas.pdf), [NEC-SE-DS](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-NEC-SE-DS-Peligro-Sismico-Diseno-sismorresistente.pdf) y [NEC-SE-AC](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/6.-NEC-SE-AC-Estructuras-de-Acero.pdf).
- [ANSI/AISC 360](https://www.aisc.org/aisc/publications/current-standards/aisc-360/) y [comparación entre 2016 y 2010](https://www.aisc.org/media/zj4fe50w/2016-to-2010-spec-comparison_final.pdf).
- `python -m unittest discover -s tests -p test_metal_frame.py -v` contrasta soluciones cerradas, equilibrio, pandeo, interacción, uniones y redimensionamiento.
- Para recrear el ejemplo define `FRAME_DEMO` como una carpeta vacía de salida y ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_metal_frame.py`. Genera el pórtico y su detalle, comprueba las mallas, reabre el archivo y verifica la memoria y su revisión.
