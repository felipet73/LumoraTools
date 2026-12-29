# Capas del corredor y Mediciones · 0.217

## De Civil 3D a Blender

1. Actualiza los complementos de Civil 3D 2027 y Blender. El panel web requiere la actualización de LumoraNet del [PR 217](https://github.com/felipet73/LumoraFrontEnd/pull/217).
2. Revisa en Civil 3D los códigos de las **formas** del ensamblaje y los enlaces Top y Datum. Reconstruye el corredor y usa **LUMORAOBRALINEAL**. Las formas con varios códigos se imputan una sola vez al primer código no vacío. Usa un código principal distinto para cada material. Las partes izquierda y derecha con el mismo código se suman. El lector usa el área de la forma o sus enlaces cerrados en coordenadas transversales.
3. Sigue la [guía de secciones y TIN](secciones-corredores.md). En **Calcular corredor** revisa los códigos, las áreas de cada PK y los tramos válidos. Si aplicas la revisión, activa el corredor y pulsa **Medir y seleccionar cruces**. Selecciona cada material para ajustar los factores de ese corredor. Guarda el .blend. **Tramos y cruces CSV** recalcula las cantidades por región y progresiva. Suma las filas de detalle por material y evita sumar otra vez la fila del sólido.
4. Para llevar las cantidades a Presupuestos, compara el XML con el mismo vínculo y número de revisión. En el panel del corredor, elige el presupuesto de obra del contexto activo. Revisa los factores y la unidad de cada rubro. Confirma las Mediciones tras comparar los importes. Cada medición representa el total del corredor por material y concepto. El CSV conserva los parciales. Los precios y APUs del rubro permanecen en Presupuestos.

## Bases de medición

Para cada código, el volumen colocado se obtiene por áreas medias de secciones consecutivas multiplicadas por la diferencia de progresivas, dentro de una región. Corte y relleno se calculan por separado contra el TIN. El volumen del sólido completo se presenta como control. Las áreas medias pueden diferir del sólido triangulado, especialmente en curvas y transiciones.

El corte parte del banco. El relleno y las capas parten del volumen compactado. Introduce valores del proyecto según material y origen.

| Magnitud | Cálculo |
|---|---|
| Relación de compactación | m³ compactados por m³ en banco. Es una relación volumétrica distinta del porcentaje Proctor. |
| Banco para un relleno o capa | Volumen compactado dividido por la relación |
| Suelto | Banco × (1 + esponjamiento en % / 100) |
| Transporte | Suelto × distancia cargada en km, en m³·km |

Los valores iniciales 0 %, 1 y 0 km son neutros. No representan datos ensayados. Introduce la distancia efectiva por material y verifica si el transporte ya está incluido en el APU. Si reutilizas el corte para relleno, imputa el viaje una sola vez. El programa no conoce las rutas de suministro ni compensa automáticamente los volúmenes entre orígenes y destinos.

## Revisiones y límites

Mantén el identificador del DWG, el del corredor y los códigos de forma. Un XML antiguo permite revisar el sólido sin inventar estratos a partir del espesor total. Se deja pendiente el tramo cuando falta una forma, cambia el conjunto de códigos dentro del tramo, falta geometría válida o las áreas no concuerdan con Top y Datum. La tolerancia del 1 % o 0,00001 m² comprueba consistencia geométrica, sin implicar aceptación contractual. Separa en regiones los cambios de sección en los que desaparece una capa. Revisa los tramos pendientes antes de reemplazar cantidades previas.

Las Mediciones guardan el dibujo, la revisión, la huella, el corredor, la base de pago y los factores. El guardado usa el control de versión de Presupuestos. Revisa cualquier edición manual o presupuesto modificado en otra sesión. El intercambio es de lectura desde Civil 3D y no modifica el DWG.

## Prueba reproducible

Usa Capas-R1.xml y Capas-R2.xml de tests/coordination y los hitos de la guía de secciones. Son datos sintéticos de 20 m de longitud con un ancho que pasa de 6 a 8 m.

| Código | Espesor de prueba | R1 | R2 |
|---|---:|---:|---:|
| Pave1 | 5 cm | 6 m³ | 8 m³ |
| Base | 15 cm | 18 m³ | 24 m³ |
| Subbase | 20 cm | 24 m³ | 32 m³ |

Con relación 0,90, esponjamiento 20 % y recorrido de 12 km, Base requiere en R1 20 m³ en banco, 24 m³ sueltos y 288 m³·km. En R2 el transporte pasa a 384 m³·km. Antes de usar cantidades en obra contrasta con las tablas nativas y los factores contractuales.

```sh
dotnet test civil3d/tests/Lumora.Civil3D.Tests -c Release
python -m unittest discover -s tests -p test_road_layers.py
blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_layers.py
```
