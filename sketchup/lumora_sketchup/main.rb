# Lumora para SketchUp: menú, barra de herramientas y panel HtmlDialog.
require 'sketchup.rb'
require 'json'
require 'uri'
require_relative 'bridge'

module Lumora
  module SketchUp
    DEFAULT_URL = 'http://127.0.0.1:4305/tools/sketchup/'.freeze

    # Panel address: preference, LUMORA_WEB_URL or the local development server.
    def self.panel_url
      configured = Sketchup.read_default('Lumora', 'web_url', '').to_s
      configured = ENV['LUMORA_WEB_URL'].to_s if configured.empty?
      return DEFAULT_URL if configured.empty?

      base = configured.split('#').first.split('?').first.chomp('/')
      base += '/tools' unless base.end_with?('/tools')
      "#{base}/sketchup/"
    end

    def self.allowed_origin?(url)
      uri = URI.parse(url)
      %w[https http].include?(uri.scheme) && (uri.scheme == 'https' || %w[127.0.0.1 localhost].include?(uri.host))
    rescue URI::InvalidURIError
      false
    end

    def self.dialog
      return @dialog if @dialog&.visible?

      url = panel_url
      unless allowed_origin?(url)
        UI.messagebox("La dirección de Lumora no es válida: #{url}")
        return nil
      end
      @dialog = UI::HtmlDialog.new(
        dialog_title: 'Lumora',
        preferences_key: 'Lumora.Panel',
        scrollable: true,
        resizable: true,
        width: 460,
        height: 760,
        min_width: 340,
        style: UI::HtmlDialog::STYLE_DIALOG
      )
      @dialog.set_url(url)
      @dialog.add_action_callback('lumora') do |_ctx, json|
        reply =
          begin
            Bridge.handle(JSON.parse(json.to_s))
          rescue JSON::ParserError
            { 'ok' => false, 'error' => 'BAD_REQUEST' }
          end
        @dialog.execute_script("window.__lumoraHostReply && window.__lumoraHostReply(#{JSON.generate(JSON.generate(reply))})")
      end
      @dialog
    end

    def self.toggle
      d = dialog
      return unless d

      d.visible? ? d.close : d.show
    end

    def self.configure
      current = Sketchup.read_default('Lumora', 'web_url', '').to_s
      input = UI.inputbox(['Dirección de LumoraNet (HTTPS)'], [current], 'Lumora')
      return unless input

      value = input.first.to_s.strip
      if !value.empty? && !allowed_origin?(value)
        UI.messagebox('Usa una dirección HTTPS, o http://127.0.0.1 para desarrollo.')
        return
      end
      Sketchup.write_default('Lumora', 'web_url', value)
      @dialog&.close
      @dialog = nil
    end

    unless file_loaded?(__FILE__)
      menu = UI.menu('Extensions').add_submenu('Lumora')
      menu.add_item('Abrir Lumora') { toggle }
      menu.add_item('Configurar dirección…') { configure }

      cmd = UI::Command.new('Abrir Lumora') { toggle }
      cmd.tooltip = 'Abrir Lumora'
      cmd.status_bar_text = 'Abre el panel de LumoraNet para cuantificar y enviar el modelo.'
      icon = File.join(__dir__, 'icons', 'lumora.svg')
      cmd.small_icon = icon
      cmd.large_icon = icon
      toolbar = UI::Toolbar.new('Lumora')
      toolbar.add_item(cmd)
      toolbar.restore
      file_loaded(__FILE__)
    end
  end
end
