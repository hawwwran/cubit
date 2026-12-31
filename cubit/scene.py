"""Draws a mesh.Model with OpenGL (3.2 or ES 3.0) into whatever framebuffer is bound. No GTK here;
the caller makes a context current first.

The functions come from libepoxy, which GTK itself draws with, so nothing has to be installed."""

from __future__ import annotations

import ctypes
import math
from ctypes import POINTER, byref, c_char_p, c_float, c_int, c_uint, c_void_p
from array import array
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple

from .mesh import Model
from .shapes import Cut, Vector, add, dot, unit

TRIANGLES, FAN, LINES, LOOP, FLOAT, UNSIGNED_BYTE = 4, 6, 1, 2, 0x1406, 0x1401
ARRAY_BUFFER, STATIC_DRAW = 0x8892, 0x88E4
VERTEX_SHADER, FRAGMENT_SHADER, COMPILE_STATUS, LINK_STATUS = 0x8B31, 0x8B30, 0x8B81, 0x8B82
STENCIL_BIT, STENCIL_TEST, KEEP, ZERO, INVERT, ALWAYS, NOTEQUAL = 0x400, 0x0B90, 0x1E00, 0, 0x150A, 0x0207, 0x0205
COLOR_BIT, DEPTH_BIT, DEPTH_TEST, BLEND, LEQUAL, OFFSET_FILL = 0x4000, 0x100, 0x0B71, 0x0BE2, 0x0203, 0x8037
ONE, ONE_MINUS_ALPHA = 1, 0x0303
FRAMEBUFFER, READ_BUFFER, DRAW_BUFFER, DRAW_BINDING, RENDERBUFFER = 0x8D40, 0x8CA8, 0x8CA9, 0x8CA6, 0x8D41
COLOR_ATTACHMENT, DEPTH_STENCIL_ATTACHMENT, COMPLETE = 0x8CE0, 0x821A, 0x8CD5
RGBA, RGBA8, DEPTH24_STENCIL8, MAX_SAMPLES, NEAREST = 0x1908, 0x8058, 0x88F0, 0x8D57, 0x2600

_ARGUMENTS = {
    "GenVertexArrays": (c_int, c_void_p), "BindVertexArray": (c_uint,), "DeleteVertexArrays": (c_int, c_void_p),
    "GenBuffers": (c_int, c_void_p), "BindBuffer": (c_uint, c_uint), "DeleteBuffers": (c_int, c_void_p),
    "BufferData": (c_uint, ctypes.c_ssize_t, c_void_p, c_uint),
    "ShaderSource": (c_uint, c_int, POINTER(c_char_p), c_void_p), "CompileShader": (c_uint,), "DeleteShader": (c_uint,),
    "GetShaderiv": (c_uint, c_uint, c_void_p), "GetShaderInfoLog": (c_uint, c_int, c_void_p, c_char_p),
    "AttachShader": (c_uint, c_uint), "BindAttribLocation": (c_uint, c_uint, c_char_p), "LinkProgram": (c_uint,),
    "GetProgramiv": (c_uint, c_uint, c_void_p), "UseProgram": (c_uint,), "DeleteProgram": (c_uint,),
    "UniformMatrix4fv": (c_int, c_int, ctypes.c_ubyte, c_void_p), "Uniform1i": (c_int, c_int), "Uniform1f": (c_int, c_float), "Uniform3f": (c_int,) + (c_float,) * 3, "Uniform2i": (c_int, c_int, c_int), "Uniform4f": (c_int,) + (c_float,) * 4,
    "EnableVertexAttribArray": (c_uint,), "VertexAttribPointer": (c_uint, c_int, c_uint, ctypes.c_ubyte, c_int, c_void_p),
    "DrawArrays": (c_uint, c_int, c_int), "Enable": (c_uint,), "Disable": (c_uint,), "DepthFunc": (c_uint,), "DepthMask": (ctypes.c_ubyte,),
    "ColorMask": (ctypes.c_ubyte,) * 4, "StencilFunc": (c_uint, c_int, c_uint), "StencilOp": (c_uint,) * 3,
    "BlendFunc": (c_uint, c_uint), "ClearColor": (c_float,) * 4, "Clear": (c_uint,), "PolygonOffset": (c_float, c_float),
    "Viewport": (c_int,) * 4, "GetIntegerv": (c_uint, c_void_p), "GenFramebuffers": (c_int, c_void_p), "BindFramebuffer": (c_uint, c_uint),
    "DeleteFramebuffers": (c_int, c_void_p), "GenRenderbuffers": (c_int, c_void_p), "BindRenderbuffer": (c_uint, c_uint),
    "DeleteRenderbuffers": (c_int, c_void_p), "RenderbufferStorageMultisample": (c_uint, c_int, c_uint, c_int, c_int),
    "FramebufferRenderbuffer": (c_uint,) * 4, "BlitFramebuffer": (c_int,) * 8 + (c_uint, c_uint),
    "ReadPixels": (c_int, c_int, c_int, c_int, c_uint, c_uint, c_void_p),
}
_ANSWERS = {"CreateShader": (c_uint, c_uint), "CreateProgram": (c_uint,), "GetUniformLocation": (c_int, c_uint, c_char_p),
            "CheckFramebufferStatus": (c_uint, c_uint)}

VERTEX = """
in vec3 place; in vec3 normal; in vec3 color;
uniform mat4 view; uniform mat4 projection; uniform vec4 plane; uniform ivec2 numbers;
uniform float bend; uniform vec3 aside;
out vec3 at; out vec3 facing; out vec3 paint; out vec3 spot; out float over; flat out int number;
void main() {
  vec4 seen = view * vec4(place, 1.0);
  at = seen.xyz; facing = mat3(view) * normal; paint = color;
  spot = place; over = dot(plane.xyz, place) - plane.w; number = numbers.x + numbers.y * (gl_VertexID / 3);
  float r = dot(seen.xy, seen.xy) / max(seen.z * seen.z, 1e-9);  // the lens of a photo bends what is far from its middle
  gl_Position = projection * vec4(seen.xy * (1.0 + bend * min(r, 2.0)), seen.zw);
  gl_Position.xyz += aside * gl_Position.w;
}"""
# Light from the upper left behind the viewer, and a weaker one from the right.
FRAGMENT = """
in vec3 at; in vec3 facing; in vec3 paint; in vec3 spot; in float over; flat in int number;
uniform int mode; uniform vec4 tint; uniform vec4 hatch;
out vec4 result;
void main() {
  if (over > 0.0) discard;
  if (mode == 1) { result = vec4(tint.rgb * tint.a, tint.a); return; }
  if (mode == 2) {
    float across = dot(spot, hatch.xyz) * hatch.w, soft = fwidth(across), off = abs(fract(across) - 0.5);
    float stripe = 1.0 - smoothstep(0.06, 0.06 + soft, off);
    vec3 other = dot(tint.rgb, vec3(0.3, 0.6, 0.1)) > 0.35 ? vec3(0.0) : vec3(1.0);
    result = vec4(mix(tint.rgb, other, 0.06 + 0.26 * stripe), 1.0);
    return;
  }
  if (mode == 3) { result = vec4(number & 255, (number >> 8) & 255, (number >> 16) & 255, 255) / 255.0; return; }
  vec3 eye = normalize(-at), n = normalize(facing);
  if (dot(n, eye) < 0.0) n = -n;
  vec3 key = normalize(vec3(-0.35, 0.8, 0.75)), fill = normalize(vec3(0.8, 0.1, 0.5));
  float light = 0.30 + 0.62 * max(dot(n, key), 0.0) + 0.20 * max(dot(n, fill), 0.0);
  float shine = 0.16 * pow(max(dot(n, normalize(key + eye)), 0.0), 36.0);
  vec3 base = pow(paint, vec3(2.2)) + 0.004;
  result = vec4(pow(min(base * light + shine, 1.0), vec3(1.0 / 2.2)), 1.0);
}"""


class Unavailable(Exception):
    """This computer cannot draw the model."""


class _GL:
    def __init__(self):
        try:
            library = ctypes.CDLL("libepoxy.so.0")
            # epoxy exports pointers, which it fills in at the first call
            for name, arguments in _ARGUMENTS.items():
                setattr(self, name, ctypes.CFUNCTYPE(None, *arguments).in_dll(library, f"epoxy_gl{name}"))
            for name, (answer, *arguments) in _ANSWERS.items():
                setattr(self, name, ctypes.CFUNCTYPE(answer, *arguments).in_dll(library, f"epoxy_gl{name}"))
            self.desktop = bool(library.epoxy_is_desktop_gl())
        except (OSError, ValueError, AttributeError) as error:
            raise Unavailable(str(error)) from error

    def number(self, name: int) -> int:
        value = c_int()
        self.GetIntegerv(name, byref(value))
        return value.value

    def new(self, kind: str) -> int:
        value = c_uint()
        getattr(self, f"Gen{kind}")(1, byref(value))
        return value.value

    def delete(self, kind: str, *names: int) -> None:
        getattr(self, f"Delete{kind}")(len(names), (c_uint * len(names))(*names))


FURTHEST = 2.  # r in the shader above: from there on the bend stays the same
STEP = .04  # how long a piece of a bent line may be, at the distance 1


def bent(x: float, y: float, bend: float) -> Tuple[float, float]:
    """Where a lens shows what would be at x, y, at the distance 1 and from its axis. The same as in the shader."""
    more = 1 + bend * min(x * x + y * y, FURTHEST)
    return x * more, y * more


def unbent(x: float, y: float, bend: float) -> Tuple[float, float]:
    flat = x, y
    for _i in range(12 if bend else 0):
        more = 1 + bend * min(flat[0] ** 2 + flat[1] ** 2, FURTHEST)
        flat = x / more, y / more
    return flat


class Look(NamedTuple):
    """What the camera sees in a view of some size, in pixels from the upper left corner."""
    eye: Vector
    right: Vector
    up: Vector
    toward: Vector
    middle: Tuple[float, float]
    focus: float  # pixels per millimetre, one millimetre from the eye
    near: float  # what is closer to the eye, or behind it, has no place in the view
    bend: float = 0.  # of the lens

    def ahead(self, point: Vector) -> bool:
        return -dot(add(point, self.eye, -1), self.toward) >= self.near

    def line(self, points: Sequence[Vector]) -> List[List[Tuple[float, float]]]:
        """The parts of a line that are ahead."""
        parts: List[List[Tuple[float, float]]] = [[]]
        for i, point in enumerate(points):
            if i and self.ahead(point) != self.ahead(points[i - 1]):
                last = points[i - 1]
                a, b = (-dot(add(p, self.eye, -1), self.toward) - self.near for p in (last, point))
                parts[-1].append(self._flat(add(last, add(point, last, -1), a / (a - b))))
                if b < 0:
                    parts.append([])
            if self.ahead(point):
                parts[-1].append(self._flat(point))
        return [[self._shown(*place) for place in (_pieces(part) if self.bend else part)] for part in parts if len(part) > 1]

    def project(self, point: Vector) -> Tuple[float, float]:
        return self._shown(*self._flat(point))

    def _flat(self, point: Vector) -> Tuple[float, float]:
        """At the distance 1, right and up from the axis, without the bend."""
        to = add(point, self.eye, -1)
        away = max(-dot(to, self.toward), self.near * .99)
        return dot(to, self.right) / away, dot(to, self.up) / away

    def _shown(self, x: float, y: float) -> Tuple[float, float]:
        x, y = bent(x, y, self.bend)
        return self.middle[0] + self.focus * x, self.middle[1] - self.focus * y

    def pixel(self, point: Vector) -> float:
        """Millimetres in a pixel as far away as this point."""
        return max(-dot(add(point, self.eye, -1), self.toward), 1e-6) / self.focus

    def onto(self, x: float, y: float, normal: Vector, point: Vector) -> Vector:
        """The place seen at x, y in the plane through the point."""
        right, up = unbent((x - self.middle[0]) / self.focus, (self.middle[1] - y) / self.focus, self.bend)
        ray = unit(add(add(tuple(-t for t in self.toward), self.right, right), self.up, up))
        slope = dot(ray, normal)
        if abs(slope) < 1e-4:
            return point
        return add(self.eye, ray, dot(add(point, self.eye, -1), normal) / slope)


def _pieces(line: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """With more places along the line where the lens bends it."""
    out = [line[0]]
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        dx, dy = bx - ax, by - ay
        long = math.hypot(dx, dy)
        if long > STEP:
            nearest = -(ax * dx + ay * dy) / long ** 2
            half = math.sqrt(max(0., FURTHEST - (ax + nearest * dx) ** 2 - (ay + nearest * dy) ** 2)) / long
            first, last = max(0., nearest - half), min(1., nearest + half)
            count = math.ceil((last - first) * long / STEP)
            shares = [first + (last - first) * i / count for i in range(count + 1)] if count > 0 else []
            out += [(ax + share * dx, ay + share * dy) for share in shares if 0 < share < 1]
        out.append((bx, by))
    return out


class Camera:
    """Turns around a point of the model; the model stands upright, Z up."""
    ANGLE = math.radians(28)
    bend = 0.

    def __init__(self, low: List[float], high: List[float]):
        self.center = [(a + b) / 2 for a, b in zip(low, high)]
        self.radius = max(math.dist(low, high) / 2, 1e-6)
        self.reset()

    def reset(self) -> None:
        self.yaw, self.pitch, self.zoom = math.radians(-45), math.radians(33), 1.
        self.target = list(self.center)

    @property
    def pose(self) -> Tuple[float, ...]:
        """All that tells what is seen where."""
        return self.yaw, self.pitch, self.zoom, *self.target

    def turn(self, yaw: float, pitch: float) -> None:
        self.yaw += yaw
        self.pitch = max(-math.pi / 2, min(math.pi / 2, self.pitch + pitch))

    def closer(self, times: float) -> None:
        self.zoom = max(.2, min(40., self.zoom * times))

    def _axes(self) -> Tuple[Tuple[float, ...], Tuple[float, ...], Tuple[float, ...]]:
        """Right, up and towards the viewer."""
        sy, cy, sp, cp = math.sin(self.yaw), math.cos(self.yaw), math.sin(self.pitch), math.cos(self.pitch)
        return (-sy, cy, 0.), (-sp * cy, -sp * sy, cp), (cp * cy, cp * sy, sp)

    def _distance(self, width: int, height: int) -> float:
        return 1.1 * self.radius / math.sin(self.ANGLE / 2) / min(1., width / height) / self.zoom

    def move(self, x: float, y: float, width: int, height: int) -> None:
        """Moves the model by so many pixels of a view of this size."""
        step = 2 * self._distance(width, height) * math.tan(self.ANGLE / 2) / height
        right, up, _toward = self._axes()
        moved = [t - r * x * step + u * y * step for t, r, u in zip(self.target, right, up)]
        if math.dist(moved, self.center) < 1.5 * self.radius:  # not out of sight
            self.target = moved

    def look(self, width: int, height: int) -> Look:
        axes, distance = self._axes(), self._distance(width, height)
        return Look(add(tuple(self.target), axes[2], distance), *axes, (width / 2, height / 2), height / 2 / math.tan(self.ANGLE / 2), distance / 50)

    def matrices(self, width: int, height: int):
        """View and projection, column by column."""
        distance = self._distance(width, height)
        axes = self._axes()
        view = [axis[column] for column in range(3) for axis in axes]
        view = [*view[0:3], 0., *view[3:6], 0., *view[6:9], 0.,
                *(-sum(a * t for a, t in zip(axis, self.target)) for axis in axes[:2]),
                -sum(a * t for a, t in zip(axes[2], self.target)) - distance, 1.]
        reach = 1.35 * (self.radius + math.dist(self.target, self.center))
        near, far = max(distance - reach, distance / 200, self.radius / 1000), distance + reach
        tall = 1 / math.tan(self.ANGLE / 2)
        projection = [tall * height / width, 0, 0, 0, 0, tall, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]
        return view, projection


class _Sheet:
    """Points in the memory of the graphics card, with what belongs to each."""

    def __init__(self, gl: _GL, *attributes: Tuple[array, int, int]):
        self.gl, self.vertices, self.buffers = gl, gl.new("VertexArrays"), []
        gl.BindVertexArray(self.vertices)
        for place, (values, count, kind) in enumerate(attributes):
            self.buffers.append(gl.new("Buffers"))
            gl.BindBuffer(ARRAY_BUFFER, self.buffers[-1])
            start, length = values.buffer_info()
            gl.BufferData(ARRAY_BUFFER, length * values.itemsize, start, STATIC_DRAW)
            gl.EnableVertexAttribArray(place)
            gl.VertexAttribPointer(place, count, kind, kind == UNSIGNED_BYTE, 0, None)
        gl.BindVertexArray(0)
        self.count = len(attributes[0][0]) // 3

    def draw(self, how: int, first: int = 0, count: Optional[int] = None) -> None:
        self.gl.BindVertexArray(self.vertices)
        self.gl.DrawArrays(how, first, self.count if count is None else count)

    def free(self) -> None:
        self.gl.delete("Buffers", *self.buffers)
        self.gl.delete("VertexArrays", self.vertices)


def contour(model: Model, eye: Vector) -> array:
    """The lines between a triangle that is seen from there and one that is turned away. Those
    where a triangle has no neighbour are among the edges of the model."""
    points, corners = model.vertices, model.corners
    front = [dot(normal, add(eye, points[corners[i * 3]], -1)) > 0 for i, normal in enumerate(model.facets)]
    out = array("f")
    for side, other in enumerate(model.beside):
        triangle = side // 3
        if other > triangle and front[other] != front[triangle]:
            out.extend(points[corners[side]])
            out.extend(points[corners[side + 1 if side % 3 < 2 else side - 2]])
    return out


class Lit(NamedTuple):
    """A face to colour: some triangles of the model, or outlines in the plane of the cut."""
    triangles: Sequence[int]
    outlines: Sequence[Sequence[Vector]]
    color: Tuple[float, float, float, float]


class Hit(NamedTuple):
    """What is seen at a pixel: a triangle of the model, or a region of the cut."""
    triangle: Optional[int]
    region: Optional[int]
    x: float
    y: float


Loops = List[Tuple[int, int]]  # first point and count
SHADED, PLAIN, HATCHED, NUMBERED = range(4)
EDGE, FRAME = (.13, .15, .18, .75), (.06, .48, .45, .9)
OUTLINE = ((2.6, (1., 1., 1., 1.)), (1.3, (.85, .29, .05, 1.)))  # pixels to each side, and the colour
GLOW, HALO = (1.5, (.06, .62, .56, .16)), (4.8, (.06, .62, .56, .2))  # for a model that is chosen or pointed at, over its edges and around its outline: faint, since _wide draws each line 12 times


class Scene:
    def __init__(self, model: Model):
        self.gl = gl = _GL()
        self.model = model
        self.camera = Camera(model.low, model.high)
        self._program = self._build()
        for name in ("view", "projection", "plane", "numbers", "mode", "tint", "hatch", "bend", "aside"):
            setattr(self, f"_{name}", gl.GetUniformLocation(self._program, name.encode()))
        self._faces = _Sheet(gl, (model.points, 3, FLOAT), (model.normals, 3, FLOAT), (model.colors, 3, UNSIGNED_BYTE))
        self._edges = _Sheet(gl, (model.edges, 3, FLOAT))
        self._cut: Optional[Cut] = None
        self._cap: Optional[_Sheet] = None  # the frame of the plane, then the outlines
        self._regions: List[Tuple[Loops, Tuple[float, ...]]] = []
        self._lit: Optional[_Sheet] = None
        self._lights: List[Tuple[int, int, Loops, Tuple[float, ...]]] = []
        self._canvas: Tuple = ()
        self._size = (0, 0)
        self._contour: Optional[_Sheet] = None
        self._numbered: Tuple = ()  # frame and buffers with the number of what is seen at each pixel
        self._numbered_for: Tuple = ()

    def _build(self) -> int:
        gl = self.gl
        head = "#version 150\n" if gl.desktop else "#version 300 es\nprecision highp float; precision highp int;\n"
        program, state = gl.CreateProgram(), c_int()
        for kind, source in ((VERTEX_SHADER, VERTEX), (FRAGMENT_SHADER, FRAGMENT)):
            shader = gl.CreateShader(kind)
            gl.ShaderSource(shader, 1, byref(c_char_p((head + source).encode())), None)
            gl.CompileShader(shader)
            gl.GetShaderiv(shader, COMPILE_STATUS, byref(state))
            if not state.value:
                log = ctypes.create_string_buffer(2000)
                gl.GetShaderInfoLog(shader, 2000, None, log)
                raise Unavailable(log.value.decode(errors="replace"))
            gl.AttachShader(program, shader)
            gl.DeleteShader(shader)
        for place, name in enumerate((b"place", b"normal", b"color")):
            gl.BindAttribLocation(program, place, name)
        gl.LinkProgram(program)
        gl.GetProgramiv(program, LINK_STATUS, byref(state))
        if not state.value:
            raise Unavailable("the shaders do not link")
        return program

    # --- what is shown
    def cut(self, cut: Optional[Cut], frame: Sequence[Vector] = ()) -> None:
        """Takes away what is above the plane, and fills what it goes through."""
        if self._cap:
            self._cap.free()
        self._cut, self._cap, self._regions, self._numbered_for = cut, None, [], ()
        if cut:
            points = array("f", (c for p in frame for c in p))
            for region in cut.regions:
                self._regions.append((self._loops(points, region.outlines), tuple(c / 255 for c in region.color)))
            self._cap = _Sheet(self.gl, (points, 3, FLOAT))

    def light(self, faces: Sequence[Lit]) -> None:
        if self._lit:
            self._lit.free()
        self._lit, self._lights = None, []
        points = array("f")
        for face in faces:
            first = len(points) // 3
            for triangle in face.triangles:
                points.extend(self.model.points[triangle * 9:triangle * 9 + 9])
            self._lights.append((first, len(points) // 3 - first, self._loops(points, face.outlines), face.color))
        if points:
            self._lit = _Sheet(self.gl, (points, 3, FLOAT))

    def contour(self, eye: Vector) -> None:
        """Finds the edge of the model as seen from there, for outline()."""
        if self._contour:
            self._contour.free()
        self._contour = _Sheet(self.gl, (contour(self.model, eye), 3, FLOAT))

    @staticmethod
    def _loops(points: array, outlines: Sequence[Sequence[Vector]]) -> Loops:
        loops = []
        for outline in outlines:
            loops.append((len(points) // 3, len(outline)))
            points.extend(c for p in outline for c in p)
        return loops

    # --- drawing
    def _framebuffer(self, width: int, height: int, samples: int) -> Tuple[int, int, int]:
        gl = self.gl
        frame, color, depth = gl.new("Framebuffers"), gl.new("Renderbuffers"), gl.new("Renderbuffers")
        gl.BindFramebuffer(FRAMEBUFFER, frame)
        for buffer, kind, place in ((color, RGBA8, COLOR_ATTACHMENT), (depth, DEPTH24_STENCIL8, DEPTH_STENCIL_ATTACHMENT)):
            gl.BindRenderbuffer(RENDERBUFFER, buffer)
            gl.RenderbufferStorageMultisample(RENDERBUFFER, samples, kind, width, height)
            gl.FramebufferRenderbuffer(FRAMEBUFFER, place, RENDERBUFFER, buffer)
        if gl.CheckFramebufferStatus(FRAMEBUFFER) != COMPLETE:
            raise Unavailable("no framebuffer")
        return frame, color, depth

    def _drop(self, buffers: Tuple) -> None:
        if buffers:
            self.gl.delete("Framebuffers", buffers[0])
            self.gl.delete("Renderbuffers", *buffers[1:])

    def _smooth_canvas(self, width: int, height: int) -> int:
        """A framebuffer with several samples per pixel; GTK's own has one, and edges would be jagged."""
        if self._size != (width, height):
            self._drop(self._canvas)
            self._canvas = ()
            self._canvas, self._size = self._framebuffer(width, height, min(4, self.gl.number(MAX_SAMPLES))), (width, height)
        return self._canvas[0]

    def _start(self, width: int, height: int) -> None:
        gl = self.gl
        gl.Viewport(0, 0, width, height)
        gl.DepthMask(1)
        gl.ClearColor(0, 0, 0, 0)
        gl.Clear(COLOR_BIT | DEPTH_BIT | STENCIL_BIT)
        gl.UseProgram(self._program)
        view, projection = self.camera.matrices(width, height)
        gl.UniformMatrix4fv(self._view, 1, 0, (c_float * 16)(*view))
        gl.UniformMatrix4fv(self._projection, 1, 0, (c_float * 16)(*projection))
        gl.Uniform1f(self._bend, self.camera.bend)
        gl.Uniform3f(self._aside, 0, 0, 0)
        gl.Enable(DEPTH_TEST)
        gl.DepthFunc(LEQUAL)
        gl.Disable(BLEND)
        gl.Enable(OFFSET_FILL)  # the faces a little back, so that their edges are in front of them
        gl.PolygonOffset(1, 1)

    def _clip(self, on: bool = True) -> None:
        """What lies in the plane of the cut must not be clipped by it."""
        self.gl.Uniform4f(self._plane, *((*self._cut.normal, self._cut.depth) if on and self._cut else (0, 0, 0, 1)))

    def _fill(self, sheet: _Sheet, loops: Loops) -> None:
        """An outline with holes: a point is inside when an odd number of the fans covers it."""
        gl = self.gl
        gl.Enable(STENCIL_TEST)
        gl.Disable(DEPTH_TEST)
        gl.ColorMask(0, 0, 0, 0)
        gl.StencilFunc(ALWAYS, 0, 1)
        gl.StencilOp(KEEP, KEEP, INVERT)
        for loop in loops:
            sheet.draw(FAN, *loop)
        gl.ColorMask(1, 1, 1, 1)
        gl.Enable(DEPTH_TEST)
        gl.StencilFunc(NOTEQUAL, 0, 1)
        gl.StencilOp(ZERO, ZERO, ZERO)
        for loop in loops:
            sheet.draw(FAN, *loop)
        gl.Disable(STENCIL_TEST)

    def _wide(self, reach: float, color: Tuple[float, ...], width: int, height: int) -> None:
        """The edges and the contour in lines that wide to each side. OpenGL has no wide lines any more."""
        gl = self.gl
        gl.Uniform4f(self._tint, *color)
        for i in range(12):
            x, y = math.cos(math.tau * i / 12) * reach, math.sin(math.tau * i / 12) * reach
            gl.Uniform3f(self._aside, 2 * x / width, 2 * y / height, -.0004)
            for sheet in filter(None, (self._edges, self._contour)):
                sheet.draw(LINES)
        gl.Uniform3f(self._aside, 0, 0, 0)

    def draw(self, width: int, height: int, glow: float = 0) -> None:
        """The model on a transparent ground (premultiplied alpha). With `glow` the edges in sight are lit, and
        its contour, which has to be found before: so many pixels of the picture make one of the screen."""
        gl, target = self.gl, self.gl.number(DRAW_BINDING)
        gl.BindFramebuffer(FRAMEBUFFER, self._smooth_canvas(width, height))
        self._start(width, height)
        self._clip()
        gl.Uniform1i(self._mode, SHADED)
        self._faces.draw(TRIANGLES)
        if self._cap:
            self._clip(False)
            gl.Uniform1i(self._mode, HATCHED)
            step = 2 ** round(math.log2(9 * self.camera.look(width, height).pixel(tuple(self.camera.target)) * max(1, height / 900)))
            gl.Uniform4f(self._hatch, *unit(add(self._cut.right, self._cut.up, .5)), 1 / step)
            for loops, color in self._regions:
                gl.Uniform4f(self._tint, *color, 1)
                self._fill(self._cap, loops)
        gl.Enable(BLEND)
        gl.BlendFunc(ONE, ONE_MINUS_ALPHA)
        gl.Uniform1i(self._mode, PLAIN)
        for first, count, loops, color in self._lights:
            gl.Uniform4f(self._tint, *color)
            self._clip()
            self._lit.draw(TRIANGLES, first, count)
            self._clip(False)
            self._fill(self._lit, loops)
        gl.Disable(OFFSET_FILL)
        gl.Uniform4f(self._tint, *EDGE)
        self._clip()
        self._edges.draw(LINES)
        if self._cap:
            self._clip(False)
            for loops, _color in self._regions:
                for loop in loops:
                    self._cap.draw(LOOP, *loop)
            gl.Uniform4f(self._tint, *FRAME)
            self._cap.draw(LOOP, 0, 4)
        if glow:
            self._clip()
            gl.DepthMask(0)
            self._wide(GLOW[0] * glow, GLOW[1], width, height)
            gl.DepthMask(1)
        self._finish()
        self._hand_over(target, width, height)

    def outline(self, width: int, height: int, factor: int = 1, glow: bool = False) -> None:
        """Only the edges that are in sight, in lines wide enough for a photo; with `glow` in a light halo."""
        gl, target = self.gl, self.gl.number(DRAW_BINDING)
        gl.BindFramebuffer(FRAMEBUFFER, self._smooth_canvas(width, height))
        self._start(width, height)
        self._clip(False)
        gl.Uniform1i(self._mode, PLAIN)
        gl.PolygonOffset(2, 4)
        gl.ColorMask(0, 0, 0, 0)
        self._faces.draw(TRIANGLES)
        gl.ColorMask(1, 1, 1, 1)
        gl.DepthMask(0)
        if glow:
            gl.Enable(BLEND)
            gl.BlendFunc(ONE, ONE_MINUS_ALPHA)
            self._wide(HALO[0] * factor, HALO[1], width, height)
            gl.Disable(BLEND)
        for reach, color in OUTLINE:
            self._wide(reach * factor, color, width, height)
        gl.DepthMask(1)
        self._finish()
        self._hand_over(target, width, height)

    def _hand_over(self, target: int, width: int, height: int) -> None:
        gl = self.gl
        gl.BindFramebuffer(READ_BUFFER, self._canvas[0])
        gl.BindFramebuffer(DRAW_BUFFER, target)
        gl.BlitFramebuffer(0, 0, width, height, 0, 0, width, height, COLOR_BIT, NEAREST)
        gl.BindFramebuffer(FRAMEBUFFER, target)

    def _finish(self) -> None:
        gl = self.gl
        gl.BindVertexArray(0)
        gl.Disable(OFFSET_FILL)
        gl.Disable(BLEND)
        gl.Disable(DEPTH_TEST)
        gl.UseProgram(0)

    def hit(self, x: float, y: float, width: int, height: int, reach: int = 6) -> Optional[Hit]:
        """What is seen at x, y or, when nothing is, at the nearest pixel within reach."""
        gl = self.gl
        now = (width, height, self.camera.pose)
        if self._numbered_for[:2] != now[:2]:
            self._drop(self._numbered)
            self._numbered = ()
            self._numbered = self._framebuffer(width, height, 0)
        gl.BindFramebuffer(FRAMEBUFFER, self._numbered[0])
        if self._numbered_for != now:
            self._start(width, height)
            self._clip()
            gl.Uniform1i(self._mode, NUMBERED)
            gl.Uniform2i(self._numbers, 1, 1)
            self._faces.draw(TRIANGLES)
            self._clip(False)
            for region, (loops, _color) in enumerate(self._regions):
                gl.Uniform2i(self._numbers, 1 + len(self.model.facets) + region, 0)
                self._fill(self._cap, loops)
            self._finish()
            self._numbered_for = now
        side = 2 * reach + 1
        left, low = int(x) - reach, height - 1 - int(y) - reach
        pixels = ctypes.create_string_buffer(side * side * 4)  # stays 0 beyond the border
        gl.ReadPixels(left, low, side, side, RGBA, UNSIGNED_BYTE, pixels)
        gl.BindFramebuffer(FRAMEBUFFER, 0)
        seen = pixels.raw
        near = [(math.hypot(i % side - reach, i // side - reach), i) for i in range(side * side)
                if seen[i * 4 + 3] and 0 <= left + i % side < width and 0 <= low + i // side < height]
        if not near:
            return None
        i = min(near)[1]
        number = int.from_bytes(seen[i * 4:i * 4 + 3], "little") - 1
        place = x + i % side - reach, y - (i // side - reach)
        count = len(self.model.facets)
        return Hit(number, None, *place) if number < count else Hit(None, number - count, *place)

    def picture(self, width: int, height: int, draw: Optional[Callable[[], None]] = None) -> bytes:
        """Rows of premultiplied RGBA from the top; of what `draw` draws, or the model."""
        gl = self.gl
        buffers = self._framebuffer(width, height, 0)
        draw() if draw else self.draw(width, height)
        pixels = ctypes.create_string_buffer(width * height * 4)
        gl.ReadPixels(0, 0, width, height, RGBA, UNSIGNED_BYTE, pixels)
        gl.BindFramebuffer(FRAMEBUFFER, 0)
        self._drop(buffers)
        row, rows = width * 4, pixels.raw
        return b"".join(rows[y * row:(y + 1) * row] for y in reversed(range(height)))

    def free(self) -> None:
        self._drop(self._canvas)
        self._drop(self._numbered)
        self._canvas, self._numbered, self._size, self._numbered_for = (), (), (0, 0), ()
        for sheet in (self._faces, self._edges, self._cap, self._lit, self._contour):
            if sheet:
                sheet.free()
        self.gl.DeleteProgram(self._program)
