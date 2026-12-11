# Lumora para SketchUp: carga la extensión (Extensiones › Lumora).
require 'sketchup.rb'
require 'extensions.rb'

module Lumora
  module SketchUp
    unless file_loaded?(__FILE__)
      ex = SketchupExtension.new('Lumora', 'lumora_sketchup/main')
      ex.description = 'Panel de LumoraNet en SketchUp: cuantificación, exportación SKP/IFC y archivos del proyecto.'
      ex.version = '0.1.0'
      ex.creator = 'Lumora'
      ex.copyright = 'Lumora'
      Sketchup.register_extension(ex, true)
      file_loaded(__FILE__)
    end
  end
end
