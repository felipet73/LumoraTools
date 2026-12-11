# SketchUp bridge tests with a minimal stand-in for the SketchUp API (ruby tests/test_sketchup_bridge.rb).
require 'minitest/autorun'

module Sketchup
  class Face; end
  class Group; end
  class ComponentInstance; end
  class << self
    attr_accessor :active_model, :pro

    def version = '25.0.571'
    def is_pro? = pro
  end
end

module Geom
  class Vec
    def initialize(l) = @l = l
    def length = @l
  end

  class Transformation
    def initialize(s = 1.0) = @s = s
    def *(other) = Transformation.new(@s * other.scale)
    def scale = @s
    def xaxis = Vec.new(@s)
    def yaxis = Vec.new(@s)
    def zaxis = Vec.new(@s)
  end
end

module UI
  class << self
    attr_accessor :opened

    def openURL(url) = (self.opened = url)
  end
end

require_relative '../sketchup/lumora_sketchup/bridge'

Mat = Struct.new(:display_name)
Layer = Struct.new(:name, :visible) do
  def visible? = visible
end

class FakeFace < Sketchup::Face
  attr_reader :material, :back_material, :layer

  def initialize(area_in2, material, layer = nil)
    @a = area_in2
    @material = material
    @back_material = nil
    @layer = layer
  end

  def hidden? = false
  def area(t) = @a * t.scale * t.scale
end

class FakeDefinition
  attr_reader :name, :entities

  def initialize(name, entities)
    @name = name
    @entities = entities
  end
end

class FakeInstance < Sketchup::ComponentInstance
  attr_reader :definition, :transformation, :layer

  def initialize(definition, scale = 1.0, volume_in3 = nil)
    @definition = definition
    @transformation = Geom::Transformation.new(scale)
    @volume = volume_in3
    @layer = Layer.new('Layer0', true)
  end

  def hidden? = false
  def manifold? = !@volume.nil?
  def volume = @volume
end

class FakeModel
  attr_reader :entities

  def initialize(entities) = @entities = entities
  def path = 'C:/obra/casa.skp'
  def title = 'casa'
end

class BridgeTest < Minitest::Test
  B = Lumora::SketchUp::Bridge

  def setup
    wall = FakeFace.new(1550.0031, Mat.new('Ladrillo'), Layer.new('Muros', true)) # 1 m²
    hidden_tag = FakeFace.new(1550.0031, Mat.new('Vidrio'), Layer.new('Oculto', false))
    door = FakeDefinition.new('Puerta 90', [FakeFace.new(1550.0031, nil)])
    block = FakeDefinition.new('Bloque', [])
    Sketchup.active_model = FakeModel.new([
      wall, hidden_tag,
      FakeInstance.new(door), FakeInstance.new(door),
      FakeInstance.new(block, 2.0, 61_023.7441) # 1 m³ in its own coordinates, scaled ×2 by its parent? no: own transform
    ])
    Sketchup.pro = false
  end

  def call(action, extra = {})
    B.handle({ 'type' => "lumora.sketchup.#{action}", 'id' => 'x' }.merge(extra))
  end

  def test_protocol
    assert_equal({ 'type' => 'lumora.sketchup.hello.result', 'id' => 'x', 'ok' => true,
                   'result' => { 'host' => 'SketchUp' } }, call('hello'))
    assert_equal 'UNKNOWN_ACTION', call('nada')['error']
    assert_equal 'BAD_REQUEST', B.handle({ 'type' => 'lumora.revit.info', 'id' => '1' })['error']
  end

  def test_takeoff
    components, materials, tags, solids = call('takeoff')['result']
    assert_equal [['Componente', 'Bloque', 1], ['Componente', 'Puerta 90', 2]], components['rows']
    assert_equal [['(sin material)', 2.0], ['Ladrillo', 1.0]], materials['rows']
    assert_equal [['(sin etiqueta)', 2.0], ['Muros', 1.0]], tags['rows']
    assert_equal 'Bloque', solids['rows'][0][0]
    assert_in_delta 1.0, solids['rows'][0][2], 0.001
  end

  def test_errors
    Sketchup.active_model = nil
    assert_equal 'NO_DOCUMENT', call('info')['error']
    setup
    assert_equal 'EXPORT_UNSUPPORTED', call('export', 'format' => 'ifc')['error']
    assert_equal 'INVALID_URL', call('openUrl', 'url' => 'file:///etc/passwd')['error']
    assert call('openUrl', 'url' => 'https://lumora.test/#proyectos')['ok']
    assert_equal 'https://lumora.test/#proyectos', UI.opened
  end
end
