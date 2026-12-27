"""A stand-in for the `td` module, which exists only inside TouchDesigner.

It has operators, parameters and wires, which is enough to run the scripts in
td/ and td_bridge/. Nothing cooks. A test says what the channels and pictures
are, then reads what the parameters that use them evaluate to.
"""
from __future__ import annotations

import threading
from pathlib import Path
from types import ModuleType, SimpleNamespace

OPERATOR_TYPES = """
    cameraCOMP chopexecuteDAT circleTOP compositeTOP constantCHOP executeDAT
    feedbackTOP levelTOP limitCHOP logicCHOP mathCHOP nullCHOP nullTOP
    renameCHOP selectCHOP selectTOP textDAT transformTOP
""".split()

MENUS = {  # what the scripts choose from, by parameter, as TouchDesigner has it
    "Colortype": ["constant", "random", "source", "velocity", "turb", "ageL",
                  "velocityL", "er", "eg", "eb", "ea"],
    "format": ["useinput", "rgba8fixed", "rgba16float", "rgba32float"],
    "match": ["index", "name"],
    "operand": ["add", "maximum", "over"],
    "orthoorigin": ["bottomleft", "center"],
    "projection": ["perspective", "ortho", "persporthoblend", "custommatrix"],
    "Shape": ["sphere", "box", "torus", "spheresurf", "boxsurf", "torussurf",
              "rectangle", "circle", "disc", "line"],
    "Texture": ["square", "circle", "snow", "leaf", "char", "custom"],
    "Webcam": ["FaceTime HD Camera"],
}

# How the particle component comes, for the settings that get in the way.
PARTICLES = {"Camera": "./camera", "Colortype": "source", "Displaybounds": True,
             "Speed": 1, "Texture": "leaf"}


class Par:
    """One parameter: a value, or an expression that gives one."""

    def __init__(self, owner: Op, name: str):
        self.owner, self.name, self.val, self.expr = owner, name, 0, ""
        self.menuNames = self.menuLabels = MENUS.get(name, [])

    def eval(self):
        # in TouchDesigner too, op() in an expression looks beside the owner
        return eval(self.expr, {"op": self.owner.parent.op}) if self.expr else self.val

    def __float__(self):
        return float(self.eval())

    def __mul__(self, other):
        return float(self) * other


class Pars:
    """An operator's .par. A parameter appears when it is first used."""

    def __init__(self, owner: Op):
        vars(self)["_owner"] = owner

    def __getattr__(self, name: str) -> Par:
        return vars(self).setdefault(name, Par(self._owner, name))

    def __setattr__(self, name: str, value):
        par = getattr(self, name)
        par.val, par.expr = value, ""


class Channel(float):
    def __new__(cls, name: str, value: float):
        channel = super().__new__(cls, value)
        channel.name = name
        return channel


class Input:
    """One input of an operator, and what is wired to it."""

    source: Op | None = None

    def connect(self, source: Op):
        self.source = source


class Op:
    """An operator. A component is an operator that has children."""

    def __init__(self, td: ModuleType, name: str, optype="COMP", parent: Op | None = None):
        self.td, self.name, self.type, self.parent = td, name, optype, parent
        self.children: list[Op] = []
        self.par = Pars(self)
        self.text = ""
        self.channels: dict[str, float] = {}
        self.width, self.height, self.brightness = 1280, 720, 0.5
        self.inputConnectors = [Input() for _ in range(3)]
        self.outputConnectors = [SimpleNamespace(
            outOP=SimpleNamespace(name="hands"), connect=lambda target: target.connect(self))]

    @property
    def path(self) -> str:
        return f"{self.parent.path}/{self.name}" if self.parent else ""

    def op(self, path: str) -> Op | None:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("only the main thread may use TouchDesigner's operators")
        node = self.td.root if path.startswith("/") else self
        for name in path.strip("/").split("/"):
            node = next((child for child in node.children if child.name == name), None)
            if node is None:
                return None
        return node

    def create(self, optype: str, name: str) -> Op:
        self.children.append(Op(self.td, name, optype, self))
        return self.children[-1]

    def destroy(self):
        self.parent.children.remove(self)

    def loadTox(self, path: str) -> Op:
        if not Path(path).is_file():
            raise FileNotFoundError(path)
        component = self.create("COMP", Path(path).stem)
        # everything the scripts look for inside the three real components
        sparks = component.create("COMP", "particlesGpu")
        for name, value in PARTICLES.items():
            setattr(sparks.par, name, value)
        component.create("nullTOP", "video")
        component.create("COMP", "h1").create("nullCHOP", "out1")
        return component

    def pars(self) -> list[Par]:
        return [par for par in vars(self.par).values() if isinstance(par, Par)]

    def errors(self) -> str:
        return ""

    def chans(self) -> list[Channel]:
        if self.type == "constantCHOP":
            pars = vars(self.par)
            count = sum(name.startswith("name") for name in pars)
            return [Channel(pars[f"name{i}"].val, pars[f"value{i}"].val) for i in range(count)]
        return [Channel(name, value) for name, value in self.channels.items()]

    def __getitem__(self, key: str | int) -> Channel | None:
        channels = self.chans()
        if isinstance(key, int):
            return channels[key] if key < len(channels) else None
        return next((channel for channel in channels if channel.name == key), None)

    def numpyArray(self) -> list:
        """Rows of RGBA pixels, all of one brightness."""
        return [[[self.brightness] * 3 + [1.0]] * self.width] * self.height

    @property
    def module(self) -> ModuleType:
        """The script in a DAT, run with TouchDesigner's names in scope."""
        if "_module" not in vars(self):
            self._module = ModuleType(self.name)
            vars(self._module).update(vars(self.td))
            exec(compile(self.text, self.path, "exec"), vars(self._module))
        return self._module


def make_td(project_folder: Path, samples_folder: Path) -> ModuleType:
    """A fresh `td` with an empty /project1, for sys.modules."""
    td = ModuleType("td")
    td.root = Op(td, "")
    td.root.create("COMP", "project1")
    td.op = td.root.op
    td.app = SimpleNamespace(samplesFolder=str(samples_folder))
    saved = []
    td.project = SimpleNamespace(
        folder=str(project_folder), saved=saved,
        save=lambda path: saved.append(path) or True,
    )
    td.scheduled = []  # what run() was asked to do later
    td.run = lambda script, delayFrames=0: td.scheduled.append(script)
    for optype in OPERATOR_TYPES:
        setattr(td, optype, optype)
    return td
