local ui = require("dusklight.ui")
local config = require("dusklight.config")
local choices = {
    {"items", "Item icons and equipment"},
    {"world", "Rooms and terrain"},
    {"objects", "Characters, objects and title"},
    {"effects", "Particle effects"},
    {"interface", "Maps and other interface textures"},
}
for _, entry in ipairs(choices) do
    entry[3] = config.register({name = entry[1], type = "bool", default = true})
end

local function command()
    local groups = {}
    for _, entry in ipairs(choices) do
        if entry[3]:get() then table.insert(groups, entry[1]) end
    end
    if #groups == 0 then return nil end
    return "python3 package.py private/build private/HD-Local.dusk --groups " .. table.concat(groups, ",")
end

ui.register_mods_panel({
    build = function(panel)
        panel:add_section("1. Build on Linux")
        panel:add_text("Extract a copy of HD Bridge as a ZIP. Open res/generator/README.md and run the generator with your own disc dumps. No game files are included.")
        panel:add_section("2. Choose textures")
        for _, entry in ipairs(choices) do
            panel:add_control({kind = "toggle", label = entry[2], config_var = entry[3]})
        end
        panel:add_section("3. Package your selections")
        local preview = panel:add_text(command() or "Select at least one group.")
        panel:add_control({
            kind = "button", label = "Copy packaging command",
            on_pressed = function()
                local cmd = command()
                if cmd then ui.set_clipboard_text(cmd) end
                preview:set_text(cmd or "Select at least one group.")
            end,
        })
        panel:add_text("Run the copied command in the generator folder. Install the resulting HD-Local.dusk and enable it in Mods. Rebuild to change groups. Keep your generated pack private.")
    end,
})
