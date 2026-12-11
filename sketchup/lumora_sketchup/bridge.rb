# Answers the Lumora panel's messages ({type: "lumora.sketchup.<action>", id, ...}).
# Pure Ruby on top of the SketchUp API; no network access from SketchUp itself:
# exported files go back to the panel as base64 and the panel uploads them.
require 'json'
require 'base64'
require 'tmpdir'

module Lumora
  module SketchUp
    class HostError < StandardError
      attr_reader :code

      def initialize(code, detail = nil)
        super(detail || code)
        @code = code
      end
    end

    module Bridge
      PREFIX = 'lumora.sketchup.'.freeze
      SQ_IN_TO_M2 = 0.00064516
      CU_IN_TO_M3 = 0.000016387064
      IN_TO_M = 0.0254

      module_function

      # Returns the reply hash for one message hash.
      def handle(message)
        type = message['type']
        id = message['id']
        unless type.is_a?(String) && id.is_a?(String) && type.start_with?(PREFIX)
          return { 'type' => "#{type}.result", 'id' => id, 'ok' => false, 'error' => 'BAD_REQUEST' }
        end
        reply = { 'type' => "#{type}.result", 'id' => id }
        action = type.sub(PREFIX, '')
        result =
          case action
          when 'hello' then { 'host' => 'SketchUp' }
          when 'info' then info
          when 'takeoff' then takeoff(message['locale'] == 'en')
          when 'export' then export(message['format'])
          when 'openUrl' then open_url(message['url'])
          else raise HostError, 'UNKNOWN_ACTION'
          end
        reply.merge('ok' => true, 'result' => result)
      rescue HostError => e
        reply.merge('ok' => false, 'error' => e.code)
      rescue StandardError => e
        puts "Lumora: #{e.class}: #{e.message}"
        reply.merge('ok' => false, 'error' => 'HOST_ERROR')
      end

      def model
        m = Sketchup.active_model
        raise HostError, 'NO_DOCUMENT' unless m
        m
      end

      def document_name(m)
        name = m.path.to_s.empty? ? '' : File.basename(m.path)
        name.empty? ? (m.title.to_s.empty? ? 'Sin guardar.skp' : "#{m.title}.skp") : name
      end

      def info
        m = model
        units = %w[pulgadas pies mm cm m][m.options['UnitsOptions']['LengthUnit'].to_i] || 'm'
        {
          'host' => 'SketchUp',
          'version' => Sketchup.version,
          'document' => document_name(m),
          'units' => units,
          'elements' => m.entities.count { |e| e.is_a?(Sketchup::Group) || e.is_a?(Sketchup::ComponentInstance) },
          'details' => {
            'Componentes' => m.definitions.count { |d| !d.group? && !d.image? && d.instances.any? },
            'Materiales' => m.materials.length,
            'Etiquetas' => m.layers.length,
            'Edición' => Sketchup.is_pro? ? 'Pro' : 'Gratuita/Make'
          }
        }
      end

      # Walks the model with the accumulated transformation and visible tags.
      def walk(entities, transform, tag, &block)
        entities.each do |e|
          next if e.respond_to?(:hidden?) && e.hidden?
          next if e.respond_to?(:layer) && e.layer && !e.layer.visible?

          current_tag = e.respond_to?(:layer) && e.layer && e.layer.name != 'Layer0' ? e.layer.name : tag
          case e
          when Sketchup::Face
            yield :face, e, transform, current_tag
          when Sketchup::Group, Sketchup::ComponentInstance
            yield :instance, e, transform, current_tag
            walk(e.definition.entities, transform * e.transformation, current_tag, &block)
          end
        end
      end

      def face_area_m2(face, transform)
        # Face#area accepts a transformation so scaled instances measure correctly.
        face.area(transform) * SQ_IN_TO_M2
      end

      def takeoff(en)
        m = model
        components = Hash.new(0)
        solids = []
        by_material = Hash.new(0.0)
        by_tag = Hash.new(0.0)
        none = en ? '(none)' : '(sin material)'
        untagged = en ? '(untagged)' : '(sin etiqueta)'
        walk(m.entities, Geom::Transformation.new, nil) do |kind, e, t, tag|
          if kind == :face
            area = face_area_m2(e, t)
            mat = e.material || e.back_material
            by_material[mat ? mat.display_name : none] += area
            by_tag[tag || untagged] += area
          else
            name = e.is_a?(Sketchup::Group) ? (e.name.to_s.empty? ? (en ? 'Group' : 'Grupo') : e.name) : e.definition.name
            components[[e.is_a?(Sketchup::Group) ? 'Grupo' : 'Componente', name]] += 1
            if e.respond_to?(:manifold?) && e.manifold?
              volume = e.volume * CU_IN_TO_M3 * scale_factor(t)
              solids << [name, tag || untagged, volume.round(4)] if volume > 0
            end
          end
        end
        raise HostError, 'NO_ELEMENTS' if components.empty? && by_material.empty?

        [
          {
            'title' => en ? 'Components' : 'Componentes',
            'columns' => en ? %w[Kind Name Count] : %w[Tipo Nombre Cantidad],
            'rows' => components.sort_by { |(k, n), _| [k, n] }.map { |(k, n), c| [k, n, c] }
          },
          {
            'title' => en ? 'Areas by material' : 'Áreas por material',
            'columns' => en ? ['Material', 'Area (m²)'] : ['Material', 'Área (m²)'],
            'rows' => by_material.sort.map { |k, v| [k, v.round(3)] }
          },
          {
            'title' => en ? 'Areas by tag' : 'Áreas por etiqueta',
            'columns' => en ? ['Tag', 'Area (m²)'] : ['Etiqueta', 'Área (m²)'],
            'rows' => by_tag.sort.map { |k, v| [k, v.round(3)] }
          },
          {
            'title' => en ? 'Solid volumes' : 'Volúmenes de sólidos',
            'columns' => en ? ['Name', 'Tag', 'Volume (m³)'] : ['Nombre', 'Etiqueta', 'Volumen (m³)'],
            'rows' => solids
          }
        ]
      end

      # Volume of a solid inside scaled parents (#volume already applies its own transformation).
      def scale_factor(transform)
        x = transform.xaxis.length.to_f
        y = transform.yaxis.length.to_f
        z = transform.zaxis.length.to_f
        x * y * z
      end

      def export(format)
        m = model
        base = File.basename(document_name(m), '.skp')
        Dir.mktmpdir('lumora') do |dir|
          case format
          when 'skp'
            path = File.join(dir, "#{base}.skp")
            ok = m.respond_to?(:save_copy) ? m.save_copy(path) : false
            raise HostError, 'EXPORT_UNSUPPORTED' unless ok && File.exist?(path)

            file_reply(path, 'application/vnd.sketchup.skp')
          when 'ifc'
            raise HostError, 'EXPORT_UNSUPPORTED' unless Sketchup.is_pro?

            path = File.join(dir, "#{base}.ifc")
            ok = m.export(path, show_summary: false)
            raise HostError, 'EXPORT_UNSUPPORTED' unless ok && File.exist?(path)

            file_reply(path, 'application/x-step')
          else
            raise HostError, 'EXPORT_UNSUPPORTED'
          end
        end
      end

      def file_reply(path, mime)
        size = File.size(path)
        raise HostError, 'FILE_TOO_LARGE' if size > 200 * 1024 * 1024

        { 'name' => File.basename(path), 'mime' => mime, 'base64' => Base64.strict_encode64(File.binread(path)) }
      end

      def open_url(url)
        url = url.to_s
        raise HostError, 'INVALID_URL' unless url.start_with?('https://', 'http://127.0.0.1', 'http://localhost')

        UI.openURL(url)
        true
      end
    end
  end
end
