extends SceneTree

var cameras: Array
var camera: Camera3D
var cloud: MeshInstance3D
var index: int = 0

func _initialize() -> void:
    call_deferred("_start")

func v(a: Array) -> Vector3:
    return Vector3(float(a[0]), float(a[1]), float(a[2]))

func apply_camera(i: int) -> void:
    var c: Dictionary = cameras[i]
    var b: Array = c["basis"]
    camera.transform = Transform3D(Basis(v(b[0]), v(b[1]), v(b[2])).orthonormalized(), v(c["origin"]))

func _start() -> void:
    var data = JSON.parse_string(FileAccess.get_file_as_string("res://scene_data.json"))
    if not data is Dictionary or not data.has("points") or not data.has("cameras"):
        push_error("Invalid geometry data")
        quit(1)
        return
    cameras = data["cameras"]
    if cameras.is_empty() or data["points"].is_empty():
        quit(2)
        return
    var vertices := PackedVector3Array()
    var colors := PackedColorArray()
    for p in data["points"]:
        vertices.append(v(p))
        colors.append(Color(float(p[5])/255.0, float(p[4])/255.0, float(p[3])/255.0))
    var arrays: Array = []
    arrays.resize(Mesh.ARRAY_MAX)
    arrays[Mesh.ARRAY_VERTEX] = vertices
    arrays[Mesh.ARRAY_COLOR] = colors
    var mesh := ArrayMesh.new()
    mesh.add_surface_from_arrays(Mesh.PRIMITIVE_POINTS, arrays)
    cloud = MeshInstance3D.new()
    cloud.mesh = mesh
    var mat := StandardMaterial3D.new()
    mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    mat.vertex_color_use_as_albedo = true
    mat.use_point_size = true
    mat.point_size = 5.0
    cloud.material_override = mat
    root.add_child(cloud)
    camera = Camera3D.new()
    camera.fov = rad_to_deg(2.0 * atan(245.0 / 480.0))
    camera.near = 0.02
    camera.far = 1000.0
    root.add_child(camera)
    camera.current = true
    apply_camera(0)
    print("GODOT_GEOMETRY_LOADED points=", vertices.size(), " cameras=", cameras.size())
    if "--smoke" in OS.get_cmdline_user_args():
        for i in range(5):
            await process_frame
        await RenderingServer.frame_post_draw
        var image := root.get_texture().get_image()
        if image == null or image.is_empty():
            quit(3)
            return
        var first := image.get_pixel(0, 0)
        var distinct: int = 0
        for y in range(image.get_height()):
            for x in range(image.get_width()):
                var pixel := image.get_pixel(x, y)
                if absf(pixel.r-first.r)+absf(pixel.g-first.g)+absf(pixel.b-first.b)>0.03:
                    distinct += 1
        image.save_png("res://native-smoke.png")
        print("GODOT_RENDER_NONBACKGROUND_PIXELS=", distinct)
        quit(0 if distinct >= 16 else 4)

var last_key: bool = false

func _process(_delta: float) -> bool:
    if camera == null:
        return false
    var pressed := Input.is_key_pressed(KEY_RIGHT) or Input.is_key_pressed(KEY_LEFT)
    if pressed and not last_key:
        index = posmod(index + (1 if Input.is_key_pressed(KEY_RIGHT) else -1), cameras.size())
        apply_camera(index)
    last_key = pressed
    return false
