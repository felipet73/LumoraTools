# Lumora para SketchUp

Extensión de Ruby que abre el panel de LumoraNet dentro de SketchUp, en un `UI::HtmlDialog`.

## Instalación

1. Genera el paquete con `python scripts/package.py`, que crea `dist/lumora_sketchup.rbz`.
2. En SketchUp, ve a **Extensiones › Administrador de extensiones › Instalar extensión** y elige el `.rbz`.
3. En **Extensiones › Lumora › Configurar dirección…** escribe la URL HTTPS de LumoraNet. Si la dejas vacía, usa `LUMORA_WEB_URL` o `http://127.0.0.1:4305/tools/`.
4. Abre el panel con **Extensiones › Lumora › Abrir Lumora** o con la barra de herramientas Lumora.

## Desde el panel

- **Cantidades:**
  - componentes y grupos con su cantidad de instancias;
  - áreas por material y por etiqueta, en m², con la escala de cada instancia aplicada;
  - volúmenes de los sólidos, en m³.
- **Enviar modelo:**
  - copia `.skp` del modelo (`save_copy`, sin cambiar el archivo abierto);
  - IFC, solo en SketchUp Pro.

  El panel guarda el archivo en Archivos del proyecto.
- Las aplicaciones de Lumora se abren en el navegador con la misma cuenta.

SketchUp no hace llamadas de red: devuelve los datos al panel y el panel los sube con la sesión del usuario.
