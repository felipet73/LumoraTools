# Lumora para Blender (con Bonsai)

Complemento de Blender que vincula la escena con el panel de LumoraNet y crea **IFC 4** con Python, usando IfcOpenShell y Bonsai.

## Instalación

1. Genera el paquete con `python scripts/package.py`, que crea `dist/lumora_blender.zip`.
2. En Blender, ve a **Editar › Preferencias › Complementos › Instalar desde disco** y elige `lumora_blender.zip`.
   - En Blender 4.2 o posterior se instala como extensión; en 3.6–4.1, como complemento clásico.
3. Para crear IFC instala también [Bonsai](https://extensions.blender.org/add-ons/bonsai/), que trae IfcOpenShell. Otra opción es instalar `ifcopenshell` en el Python de Blender.
4. Opcional: en las preferencias del complemento escribe la dirección de LumoraNet. Si la dejas vacía, usa `LUMORA_WEB_URL` o el servidor local de desarrollo.

## Uso

- En la vista 3D pulsa **N › Lumora › Abrir Lumora**. Se abre el navegador con el panel vinculado a esta sesión de Blender.
- **Crear IFC** guarda un IFC en disco sin pasar por Lumora.

## Cómo se arma el IFC

Si hay un **proyecto IFC activo en Bonsai**, se exporta ese archivo tal cual. Si no, se construye uno con estas reglas:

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
- Las acciones se ejecutan en el hilo principal de Blender.
- Blender nunca recibe credenciales de Lumora: el panel sube los archivos con la sesión del usuario.
