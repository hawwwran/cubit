"""Draws a mesh.Model with OpenGL (3.2 or ES 3.0) into whatever framebuffer is bound. No GTK here;
the caller makes a context current first.

The functions come from libepoxy, which GTK itself draws with, so nothing has to be installed."""

from __future__ import annotations

import ctypes
import math
from ctypes import POINTER, byref, c_char_p, c_float, c_int, c_uint, c_void_p
from typing import List, Tuple

from .mesh import Model

TRIANGLES, LINES, FLOAT, UNSIGNED_BYTE = 4, 1, 0x1406, 0x1401
ARRAY_BUFFER, STATIC_DRAW = 0x8892, 0x88E4
VERTEX_SHADER, FRAGMENT_SHADER, COMPILE_STATUS, LINK_STATUS = 0x8B31, 0x8B30, 0x8B81, 0x8B82
COLOR_BIT, DEPTH_BIT, DEPTH_TEST, BLEND, LEQUAL, OFFSET_FILL = 0x4000, 0x100, 0x0B71, 0x0BE2, 0x0203, 0x8037
ONE, ONE_MINUS_ALPHA = 1, 0x0303
FRAMEBUFFER, READ_BUFFER, DRAW_BUFFER, DRAW_BINDING, RENDERBUFFER = 0x8D40, 0x8CA8, 0x8CA9, 0x8CA6, 0x8D41
COLOR_ATTACHMENT, DEPTH_ATTACHMENT, COMPLETE = 0x8CE0, 0x8D00, 0x8CD5
RGBA, RGBA8, DEPTH24, MAX_SAMPLES, NEAREST = 0x1908, 0x8058, 0x81A6, 0x8D57, 0x2600

_ARGUMENTS = {
    "GenVertexArrays": (c_int, c_void_p), "BindVertexArray": (c_uint,), "DeleteVertexArrays": (c_int, c_void_p),
    "GenBuffers": (c_int, c_void_p), "BindBuffer": (c_uint, c_uint), "DeleteBuffers": (c_int, c_void_p),
    "BufferData": (c_uint, ctypes.c_ssize_t, c_void_p, c_uint),
    "ShaderSource": (c_uint, c_int, POINTER(c_char_p), c_void_p), "CompileShader": (c_uint,), "DeleteShader": (c_uint,),
    "GetShaderiv": (c_uint, c_uint, c_void_p), "GetShaderInfoLog": (c_uint, c_int, c_void_p, c_char_p),
    "AttachShader": (c_uint, c_uint), "BindAttribLocation": (c_uint, c_uint, c_char_p), "LinkProgram": (c_uint,),
    "GetProgramiv": (c_uint, c_uint, c_void_p), "UseProgram": (c_uint,), "DeleteProgram": (c_uint,),
    "UniformMatrix4fv": (c_int, c_int, ctypes.c_ubyte, c_void_p), "Uniform1f": (c_int, c_float),
    "EnableVertexAttribArray": (c_uint,), "VertexAttribPointer": (c_uint, c_int, c_uint, ctypes.c_ubyte, c_int, c_void_p),
    "DrawArrays": (c_uint, c_int, c_int), "Enable": (c_uint,), "Disable": (c_uint,), "DepthFunc": (c_uint,), "DepthMask": (ctypes.c_ubyte,),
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
uniform mat4 view; uniform mat4 projection;
out vec3 at; out vec3 facing; out vec3 paint;
void main() {
  vec4 seen = view * vec4(place, 1.0);
  at = seen.xyz; facing = mat3(view) * normal; paint = color;
  gl_Position = projection * seen;
}"""
# Light from the upper left behind the viewer, and a weaker one from the right.
FRAGMENT = """
in vec3 at; in vec3 facing; in vec3 paint;
uniform float line;
out vec4 result;
void main() {
  if (line > 0.5) { result = vec4(vec3(0.13, 0.15, 0.18) * 0.75, 0.75); return; }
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


class Camera:
    """Turns around a point of the model; the model stands upright, Z up."""
    ANGLE = math.radians(28)

    def __init__(self, low: List[float], high: List[float]):
        self.center = [(a + b) / 2 for a, b in zip(low, high)]
        self.radius = max(math.dist(low, high) / 2, 1e-6)
        self.reset()

    def reset(self) -> None:
        self.yaw, self.pitch, self.zoom = math.radians(-45), math.radians(33), 1.
        self.target = list(self.center)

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

    def matrices(self, width: int, height: int):
        """View and projection, column by column."""
        distance = self._distance(width, height)
        axes = self._axes()
        view = [axis[column] for column in range(3) for axis in axes]
        view = [*view[0:3], 0., *view[3:6], 0., *view[6:9], 0.,
                *(-sum(a * t for a, t in zip(axis, self.target)) for axis in axes[:2]),
                -sum(a * t for a, t in zip(axes[2], self.target)) - distance, 1.]
        reach = 1.05 * (self.radius + math.dist(self.target, self.center))
        near, far = max(distance - reach, distance / 200, self.radius / 1000), distance + reach
        tall = 1 / math.tan(self.ANGLE / 2)
        projection = [tall * height / width, 0, 0, 0, 0, tall, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]
        return (c_float * 16)(*view), (c_float * 16)(*projection)


class Scene:
    def __init__(self, model: Model):
        self.gl = gl = _GL()
        self.camera = Camera(model.low, model.high)
        self._program = self._build()
        self._view, self._projection, self._line = (gl.GetUniformLocation(self._program, name) for name in (b"view", b"projection", b"line"))
        self._buffers: List[int] = []
        self._faces = self._upload(((model.points, 3, FLOAT), (model.normals, 3, FLOAT), (model.colors, 3, UNSIGNED_BYTE)))
        self._edges = self._upload(((model.edges, 3, FLOAT),))
        self._counts = len(model.points) // 3, len(model.edges) // 3
        self._canvas: Tuple = ()
        self._size = (0, 0)

    def _build(self) -> int:
        gl = self.gl
        head = "#version 150\n" if gl.desktop else "#version 300 es\nprecision highp float;\n"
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

    def _upload(self, attributes) -> int:
        gl = self.gl
        vertices = gl.new("VertexArrays")
        gl.BindVertexArray(vertices)
        for place, (values, count, kind) in enumerate(attributes):
            buffer = gl.new("Buffers")
            self._buffers.append(buffer)
            gl.BindBuffer(ARRAY_BUFFER, buffer)
            start, length = values.buffer_info()
            gl.BufferData(ARRAY_BUFFER, length * values.itemsize, start, STATIC_DRAW)
            gl.EnableVertexAttribArray(place)
            gl.VertexAttribPointer(place, count, kind, kind == UNSIGNED_BYTE, 0, None)
        gl.BindVertexArray(0)
        return vertices

    def _smooth_canvas(self, width: int, height: int) -> int:
        """A framebuffer with several samples per pixel; GTK's own has one, and edges would be jagged."""
        gl = self.gl
        if self._size != (width, height):
            self._drop_canvas()
            samples = min(4, gl.number(MAX_SAMPLES))
            frame, color, depth = gl.new("Framebuffers"), gl.new("Renderbuffers"), gl.new("Renderbuffers")
            self._canvas, self._size = (frame, color, depth), (width, height)
            gl.BindFramebuffer(FRAMEBUFFER, frame)
            for buffer, kind, place in ((color, RGBA8, COLOR_ATTACHMENT), (depth, DEPTH24, DEPTH_ATTACHMENT)):
                gl.BindRenderbuffer(RENDERBUFFER, buffer)
                gl.RenderbufferStorageMultisample(RENDERBUFFER, samples, kind, width, height)
                gl.FramebufferRenderbuffer(FRAMEBUFFER, place, RENDERBUFFER, buffer)
            if gl.CheckFramebufferStatus(FRAMEBUFFER) != COMPLETE:
                raise Unavailable("no framebuffer")
        return self._canvas[0]

    def _drop_canvas(self) -> None:
        if self._canvas:
            self.gl.delete("Framebuffers", self._canvas[0])
            self.gl.delete("Renderbuffers", *self._canvas[1:])
        self._canvas, self._size = (), (0, 0)

    def draw(self, width: int, height: int) -> None:
        """The model on a transparent ground (premultiplied alpha)."""
        gl, target = self.gl, self.gl.number(DRAW_BINDING)
        gl.BindFramebuffer(FRAMEBUFFER, self._smooth_canvas(width, height))
        gl.Viewport(0, 0, width, height)
        gl.DepthMask(1)
        gl.ClearColor(0, 0, 0, 0)
        gl.Clear(COLOR_BIT | DEPTH_BIT)
        gl.UseProgram(self._program)
        view, projection = self.camera.matrices(width, height)
        gl.UniformMatrix4fv(self._view, 1, 0, view)
        gl.UniformMatrix4fv(self._projection, 1, 0, projection)
        gl.Enable(DEPTH_TEST)
        gl.DepthFunc(LEQUAL)
        gl.Disable(BLEND)
        gl.Enable(OFFSET_FILL)  # the faces a little back, so that their edges are in front of them
        gl.PolygonOffset(1, 1)
        gl.Uniform1f(self._line, 0)
        gl.BindVertexArray(self._faces)
        gl.DrawArrays(TRIANGLES, 0, self._counts[0])
        gl.Disable(OFFSET_FILL)
        gl.Enable(BLEND)
        gl.BlendFunc(ONE, ONE_MINUS_ALPHA)
        gl.Uniform1f(self._line, 1)
        gl.BindVertexArray(self._edges)
        gl.DrawArrays(LINES, 0, self._counts[1])
        gl.BindVertexArray(0)
        gl.Disable(BLEND)
        gl.Disable(DEPTH_TEST)
        gl.UseProgram(0)
        gl.BindFramebuffer(READ_BUFFER, self._canvas[0])
        gl.BindFramebuffer(DRAW_BUFFER, target)
        gl.BlitFramebuffer(0, 0, width, height, 0, 0, width, height, COLOR_BIT, NEAREST)
        gl.BindFramebuffer(FRAMEBUFFER, target)

    def picture(self, size: int) -> bytes:
        """Rows of premultiplied RGBA from the top, `size` pixels square."""
        gl = self.gl
        frame, color = gl.new("Framebuffers"), gl.new("Renderbuffers")
        gl.BindFramebuffer(FRAMEBUFFER, frame)
        gl.BindRenderbuffer(RENDERBUFFER, color)
        gl.RenderbufferStorageMultisample(RENDERBUFFER, 0, RGBA8, size, size)
        gl.FramebufferRenderbuffer(FRAMEBUFFER, COLOR_ATTACHMENT, RENDERBUFFER, color)
        self.draw(size, size)
        pixels = ctypes.create_string_buffer(size * size * 4)
        gl.ReadPixels(0, 0, size, size, RGBA, UNSIGNED_BYTE, pixels)
        gl.BindFramebuffer(FRAMEBUFFER, 0)
        gl.delete("Framebuffers", frame)
        gl.delete("Renderbuffers", color)
        row = size * 4
        return b"".join(pixels.raw[y * row:(y + 1) * row] for y in reversed(range(size)))

    def free(self) -> None:
        self._drop_canvas()
        self.gl.delete("Buffers", *self._buffers)
        self.gl.delete("VertexArrays", self._faces, self._edges)
        self.gl.DeleteProgram(self._program)
