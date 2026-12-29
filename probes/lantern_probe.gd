extends Node
## Set this script as an Autoload in a development copy.

var _paths := PackedStringArray()
var _priority := PackedStringArray()
var _seen := {}
var _index := 0
var _cursor := 0
var _frame := 0
var _log: FileAccess
var _events := {}
var _pending := PackedStringArray()
var _legacy := false


func _list(path: String) -> PackedStringArray:
	var paths := PackedStringArray()
	if FileAccess.file_exists(path):
		var file := FileAccess.open(path, FileAccess.READ)
		if file:
			while not file.eof_reached():
				var item := file.get_line().trim_prefix("\ufeff")
				if item.begins_with("res://") and item.length() > 6 and not item.contains("\t"):
					paths.append(item)
	return paths


func _ready() -> void:
	set_process(false)
	var root := OS.get_environment("LANTERN_TRACE_DIR")
	if root.is_empty() or not root.is_absolute_path():
		return
	var target := root.path_join("cache.tsv")
	if FileAccess.file_exists(target):
		return
	_paths = _list(root.path_join("paths.txt"))
	if _paths.is_empty():
		return
	_priority = _list(root.path_join("priority.txt"))
	_log = FileAccess.open(target, FileAccess.WRITE)
	if _log:
		var version := Engine.get_version_info()
		_legacy = version.major == 4 and version.minor == 5
		process_mode = Node.PROCESS_MODE_ALWAYS
		set_process(true)


# Only retain path strings. Never hold a Resource beyond its original expression.
func observe(value: Resource) -> Resource:
	if value != null and OS.get_thread_caller_id() == OS.get_main_thread_id() and _legacy and _log:
		_note(value.resource_path)
	return value


func _note(path: String) -> void:
	if path.begins_with("res://") and not _events.has(path) and not path.contains("\t") and not path.contains("\n") and not path.contains("\r"):
		_events[path] = true
		_pending.append(path)


func _drain(frame: int) -> String:
	var lines := ""
	for path in _pending:
		lines += "%d\t+\t%s\n" % [frame, path]
	_pending.clear()
	return lines


func _exit_tree() -> void:
	if _legacy and _log and _frame > 0 and not _pending.is_empty():
		_log.store_string(_drain(_frame + 1) + "%d\tend\n" % (_frame + 1))
		_log.flush()


func _check(path: String) -> String:
	if not _seen.has(path) and ResourceLoader.has_cached(path):
		_seen[path] = true
		return "%d\t%s\n" % [_frame, path]
	return ""


func _process(_delta: float) -> void:
	_frame += 1
	var start := Time.get_ticks_usec()
	var lines := ""
	if _legacy:
		var scene := get_tree().current_scene
		if scene:
			_note(scene.scene_file_path)
		lines = _drain(_frame)
	for i in mini(64, _priority.size()):
		lines += _check(_priority[_cursor])
		_cursor = (_cursor + 1) % _priority.size()
	var end := mini(_index + 128, _paths.size())
	while _index < end:
		lines += _check(_paths[_index])
		_index += 1
	if _index == _paths.size():
		_index = 0
	var elapsed := Time.get_ticks_usec() - start
	_log.store_string(lines + "%d\t#\t%d\t%d\n" % [_frame, elapsed, _index])
	_log.flush()
	if _log.get_error() != OK:
		set_process(false)
		_log.close()
