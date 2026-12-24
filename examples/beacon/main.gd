extends Label

const HIDDEN = preload("res://hidden.tres")

func _ready():
    var part = "灯 标 +01"
    var path = "res://" + part + ".svg"
    var image = load(path)
    var again = load(path)
    print("PROBE double=", image == again, " cached=", ResourceLoader.has_cached(path))
    var cfg = ConfigFile.new()
    var code = cfg.load("res://settings.cfg")
    var sample = load(cfg.get_value("files", "sample")) if code == OK else null
    var shader = load("res://light.gdshader")
    var key = "uid://bu22a0j2h00kd"
    var by_id = load(key)
    print("PROBE uid=", ResourceUID.get_id_path(ResourceUID.text_to_id(key)))
    print("PROBE deps=", ResourceLoader.get_dependencies("res://main.tscn"))
    print("PROBE hidden=", HIDDEN.resource_name)
    if "--extra" in OS.get_cmdline_user_args():
        load("res://optional.tres")
    var passed = image != null and image == again and sample != null and shader != null and by_id != null
    print("PROBE passed=", passed)
    text = "BEACON    /    " + ("Passed" if passed else "Check the import log")
    text += "\n\nDynamic texture    •    Config audio    •    UID"
    text += "\nShader    •    Hidden preload    •    Cache reuse"
    text += "\n\nClose this window to finish the trace."
    if DisplayServer.get_name() == "headless":
        get_tree().quit(0 if passed else 1)
