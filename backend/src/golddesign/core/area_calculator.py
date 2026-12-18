"""محاسبه مساحت خالص دوبعدی DXF برای GoldDesign2.

کانتورهای بستهٔ مستقل و نیز قطعات بازِ متصل به هم را پردازش می‌کند.
خروجی بر حسب mm² است. هیچ مسیر بازی صرفاً به‌خاطر نزدیک بودن دو سرش
خودکار بسته نمی‌شود؛ فقط زنجیره‌ای پذیرفته می‌شود که اتصال واقعیِ
قطعات آن با تلورانس مشخص، یک حلقهٔ بدون انشعاب بسازد.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path as FilePath
from time import perf_counter
from typing import Any
import math

import ezdxf
from ezdxf import units
from ezdxf.path import make_path
from shapely.geometry import Polygon
from shapely.ops import unary_union

_UNIT_TO_MM = {
    units.IN: 25.4, units.FT: 304.8, units.MI: 1_609_344.0,
    units.MM: 1.0, units.CM: 10.0, units.M: 1_000.0,
    units.KM: 1_000_000.0, 8: 0.0000254, 9: 0.0254, units.YD: 914.4,
}

# انواع موجودیتی که برای مساحت و پیش‌نمایش پردازش می‌شوند.
SUPPORTED_ENTITY_TYPES = frozenset(
    {"LWPOLYLINE", "POLYLINE", "CIRCLE", "ELLIPSE", "SPLINE", "LINE", "ARC"}
)

# موجودیت‌هایی که هندسهٔ مساحت‌دار نمی‌سازند؛ نادیده‌گرفتن آن‌ها فقط اطلاعاتی است.
ANNOTATION_ENTITY_TYPES = frozenset(
    {"TEXT", "MTEXT", "DIMENSION", "LEADER", "MLEADER", "POINT", "ATTRIB",
     "ATTDEF", "TOLERANCE", "VIEWPORT", "XLINE", "RAY"}
)


@dataclass
class AreaResult:
    file_name: str
    drawing_unit: str
    unit_to_mm: float
    area_mm2: float
    closed_entities: int
    assembled_contours: int
    open_entities: int
    ignored_entities: int
    invalid_entities: int
    warnings: list[str] = field(default_factory=list)
    # --- فیلدهای افزوده‌شده در نسخه 2.3 (همگی از تحلیل واقعی استخراج می‌شوند) ---
    notes: list[str] = field(default_factory=list)
    gross_area_mm2: float = 0.0          # مساحت پوشش خارجی، بدون کسر حفره‌ها
    void_area_mm2: float = 0.0           # gross - net (حفره‌ها منهای جزیره‌ها)
    outer_count: int = 0                 # کانتورهای مرزی خارجی (عمق 0)
    hole_count: int = 0                  # کانتورهای حفره (عمق فرد)
    island_count: int = 0                # جزیرهٔ داخل حفره (عمق زوج غیرصفر)
    max_depth: int = 0
    bbox_mm: list[float] | None = None   # [xmin, ymin, xmax, ymax]
    entity_counts: dict[str, int] = field(default_factory=dict)
    ignored_by_type: dict[str, int] = field(default_factory=dict)
    timings_ms: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContourInfo:
    """یک کانتور بستهٔ تحلیل‌شده."""

    points: list[tuple[float, float]]    # مختصات به mm (یا واحد نقشه اگر واحد نامعلوم باشد)
    area: float
    depth: int
    source: str                           # "closed" یا "assembled"
    handles: list[str] = field(default_factory=list)

    @property
    def role(self) -> str:
        if self.depth == 0:
            return "outer"
        return "hole" if self.depth % 2 == 1 else "island"


@dataclass
class GeometryAnalysis:
    """خروجی کامل تحلیل هندسی؛ مبنای مشترک پیش‌نمایش و محاسبهٔ مساحت."""

    file_name: str
    drawing_unit: str
    unit_to_mm: float
    unit_known: bool
    contours: list[ContourInfo]
    rejected_paths: list[dict[str, Any]]
    area: float                           # مساحت خالص (قاعدهٔ تو‌در‌تویی زوج/فرد)
    gross_area: float
    bbox: list[float] | None
    closed_entities: int
    assembled_contours: int
    open_entities: int
    ignored_entities: int
    invalid_entities: int
    entity_counts: dict[str, int]
    ignored_by_type: dict[str, int]
    warnings: list[str]
    notes: list[str]
    timings_ms: dict[str, float]


class DXFAreaError(Exception):
    """خطای قابل‌فهم هنگام خواندن یا تحلیل فایل DXF.

    stage مرحلهٔ پردازشی را مشخص می‌کند که خطا در آن رخ داده (برای نمایش در گزارش عملیات):
    read | entities | contours | area
    """

    def __init__(self, message: str = "", stage: str = "read"):
        super().__init__(message)
        self.stage = stage


def _resolve_unit(doc: ezdxf.document.Drawing, unit_override: str | None) -> tuple[str, float]:
    """واحد نقشه را برمی‌گرداند؛ اگر نامعلوم باشد DXFAreaError می‌دهد."""
    if unit_override:
        aliases = {
            "mm": ("mm", 1.0), "millimeter": ("mm", 1.0), "millimeters": ("mm", 1.0),
            "cm": ("cm", 10.0), "m": ("m", 1000.0),
            "inch": ("inch", 25.4), "in": ("inch", 25.4), "ft": ("ft", 304.8),
        }
        key = unit_override.strip().lower()
        if key not in aliases:
            raise DXFAreaError(f"واحد دستیِ «{unit_override}» پشتیبانی نمی‌شود.")
        return aliases[key]
    code = int(doc.header.get("$INSUNITS", 0) or 0)
    if code == 0 or code not in _UNIT_TO_MM:
        raise DXFAreaError("واحد فایل DXF مشخص نیست یا پشتیبانی نمی‌شود؛ واحد را صریحاً تعیین کنید.")
    names = {units.IN: "inch", units.FT: "ft", units.MM: "mm", units.CM: "cm",
             units.M: "m", units.KM: "km", 8: "microinch", 9: "mil",
             units.YD: "yd", units.MI: "mile"}
    return names.get(code, f"INSUNITS:{code}"), _UNIT_TO_MM[code]


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _cluster_endpoints(endpoints: list[tuple[float, float]], tolerance: float) -> list[int]:
    """نقاط انتهایی نزدیک را با Union-Find به یک گره اتصال تبدیل می‌کند."""
    parent = list(range(len(endpoints)))
    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    # تعداد نقاط انتهایی معمولاً کم است؛ این روش ساده و قابل‌ممیزی است.
    for i in range(len(endpoints)):
        for j in range(i + 1, len(endpoints)):
            if _dist(endpoints[i], endpoints[j]) <= tolerance:
                union(i, j)
    roots = {}
    result = []
    for i in range(len(endpoints)):
        root = find(i)
        if root not in roots:
            roots[root] = len(roots)
        result.append(roots[root])
    return result


def _assemble_open_paths(paths: list[dict[str, Any]], tolerance_mm: float,
                         flatten_distance: float, warnings: list[str],
                         rejected_paths: list[dict[str, Any]] | None = None
                         ) -> tuple[list[Polygon], int, int, list[list[str]]]:
    """قطعات باز را فقط در صورت تشکیل حلقهٔ متصل و بدون انشعاب به کانتور تبدیل می‌کند.

    خروجی: (چندضلعی‌ها، تعداد مونتاژشده، تعداد ردشده، handleهای هر چندضلعی).
    قطعات ردشده در rejected_paths جمع می‌شوند تا در پیش‌نمایش نمایش داده شوند.
    """
    if rejected_paths is None:
        rejected_paths = []
    poly_handles: list[list[str]] = []
    if not paths:
        return [], 0, 0, poly_handles
    endpoints = []
    for item in paths:
        pts = item["points"]
        endpoints.extend([(pts[0][0], pts[0][1]), (pts[-1][0], pts[-1][1])])
    node_ids = _cluster_endpoints(endpoints, tolerance_mm)
    adjacency: dict[int, list[int]] = {}
    segment_nodes: list[tuple[int, int]] = []
    for i in range(len(paths)):
        a, b = node_ids[2*i], node_ids[2*i+1]
        segment_nodes.append((a, b))
        adjacency.setdefault(a, []).append(i)
        adjacency.setdefault(b, []).append(i)

    # مؤلفه‌های متصل را جدا می‌کنیم تا یک کانتور خراب، بقیه را از بین نبرد.
    unseen = set(range(len(paths)))
    polygons: list[Polygon] = []
    assembled = rejected = 0
    while unseen:
        seed = next(iter(unseen))
        stack = [seed]
        component = set()
        while stack:
            si = stack.pop()
            if si in component:
                continue
            component.add(si)
            a, b = segment_nodes[si]
            for node in (a, b):
                stack.extend(s for s in adjacency[node] if s not in component)
        unseen -= component
        nodes = {n for si in component for n in segment_nodes[si]}
        if any(len([s for s in adjacency[n] if s in component]) != 2 for n in nodes):
            rejected += len(component)
            rejected_paths.extend(paths[s_] for s_ in sorted(component))
            handles = ",".join(paths[s]["handle"] for s in sorted(component))
            warnings.append(f"قطعات باز با handleهای {handles} حلقهٔ بدون انشعاب نمی‌سازند؛ محاسبه نشدند.")
            continue

        # از یک قطعه شروع می‌کنیم و هر قطعه را در جهت درست به زنجیره می‌چسبانیم.
        first = min(component)
        start_node = segment_nodes[first][0]
        current_node = start_node
        current_seg = first
        used = set()
        contour: list[tuple[float, float]] = []
        closed = False
        while current_seg not in used:
            used.add(current_seg)
            pts = paths[current_seg]["points"]
            a, b = segment_nodes[current_seg]
            if current_node == a:
                oriented = pts
                next_node = b
            elif current_node == b:
                oriented = list(reversed(pts))
                next_node = a
            else:
                break
            if not contour:
                contour.extend(oriented)
            else:
                # نقطهٔ اتصال دوباره اضافه نمی‌شود.
                contour.extend(oriented[1:])
            current_node = next_node
            if current_node == start_node:
                closed = True
                break
            candidates = [s for s in adjacency[current_node] if s in component and s not in used]
            if len(candidates) != 1:
                break
            current_seg = candidates[0]
        if not closed or len(used) != len(component) or len(contour) < 4:
            rejected += len(component)
            rejected_paths.extend(paths[s_] for s_ in sorted(component))
            warnings.append("یک زنجیرهٔ متصل باز به حلقهٔ کامل تبدیل نشد؛ برای جلوگیری از مساحت جعلی حذف شد.")
            continue
        if _dist(contour[0], contour[-1]) > tolerance_mm:
            rejected += len(component)
            rejected_paths.extend(paths[s_] for s_ in sorted(component))
            warnings.append("خطای اتصال انتهای کانتور؛ زنجیرهٔ باز محاسبه نشد.")
            continue
        contour[-1] = contour[0]
        poly = Polygon(contour)
        if poly.is_empty or poly.area <= 0 or not poly.is_valid:
            rejected += len(component)
            rejected_paths.extend(paths[s_] for s_ in sorted(component))
            warnings.append("کانتور مونتاژشده از نظر هندسی نامعتبر یا خودمتقاطع است؛ خودکار اصلاح نشد.")
            continue
        polygons.append(poly)
        poly_handles.append([paths[s_]["handle"] for s_ in sorted(component)])
        assembled += 1
    return polygons, assembled, rejected, poly_handles


def _dedupe_polygons(polygons: list[Polygon], handles: list[list[str]],
                     sources: list[str]) -> tuple[list[Polygon], list[list[str]], list[str], int]:
    """کانتورهای کاملاً منطبق (تکراری) را فقط یک‌بار نگه می‌دارد."""
    buckets: dict[tuple, list[int]] = {}
    keep: list[int] = []
    removed = 0
    for index, poly in enumerate(polygons):
        minx, miny, maxx, maxy = poly.bounds
        key = (round(poly.area, 6), round(minx, 5), round(miny, 5), round(maxx, 5), round(maxy, 5))
        group = buckets.setdefault(key, [])
        if any(polygons[other].equals(poly) for other in group):
            removed += 1
            continue
        group.append(index)
        keep.append(index)
    return ([polygons[i] for i in keep], [handles[i] for i in keep],
            [sources[i] for i in keep], removed)


def analyze_dxf_geometry(file_path: str | FilePath, *, unit_override: str | None = None,
                         require_unit: bool = True,
                         curve_tolerance_mm: float = 0.00001,
                         join_tolerance_mm: float = 0.02) -> GeometryAnalysis:
    """هندسهٔ Model Space را تحلیل می‌کند؛ مبنای مشترک پیش‌نمایش و محاسبهٔ مساحت.

    منحنی‌ها با flattening و خطای وتر کنترل‌شده تقریب زده می‌شوند.
    قطعات باز با endpoint فاصلهٔ حداکثر join_tolerance_mm مونتاژ می‌شوند.
    کانتورهای تو در تو طبق قاعدهٔ زوج/فرد: سطح، حفره، جزیره محاسبه می‌شوند.

    اگر require_unit=False و واحد فایل نامعلوم باشد، مختصات بدون تبدیل (به واحد نقشه)
    برگردانده می‌شود و unit_known=False است؛ این حالت فقط برای پیش‌نمایش است.
    این تابع در نبود کانتور بسته خطا نمی‌دهد؛ تصمیم‌گیری با فراخواننده است.
    """
    timings: dict[str, float] = {}
    t_start = perf_counter()
    path = FilePath(file_path)
    if not path.is_file():
        raise DXFAreaError(f"فایل پیدا نشد: {path}")
    if curve_tolerance_mm <= 0 or join_tolerance_mm < 0:
        raise DXFAreaError("تلورانس منحنی باید مثبت و تلورانس اتصال نمی‌تواند منفی باشد.")
    try:
        doc = ezdxf.readfile(path)
    except (OSError, ezdxf.DXFError) as exc:
        raise DXFAreaError(f"خواندن DXF ناموفق بود: {exc}") from exc

    warnings: list[str] = []
    notes: list[str] = []
    unit_known = True
    try:
        unit_name, scale = _resolve_unit(doc, unit_override)
    except DXFAreaError:
        if require_unit:
            raise
        unit_name, scale, unit_known = "نامشخص", 1.0, False
        warnings.append("واحد فایل DXF مشخص نیست؛ پیش‌نمایش و ابعاد بر حسب واحد نقشه نمایش داده می‌شوند.")
    timings["read_ms"] = (perf_counter() - t_start) * 1000

    t_entities = perf_counter()
    flatten_distance = curve_tolerance_mm / scale
    polygons: list[Polygon] = []
    poly_handles: list[list[str]] = []
    poly_sources: list[str] = []
    open_paths: list[dict[str, Any]] = []
    entity_counts: dict[str, int] = {}
    ignored_by_type: dict[str, int] = {}
    ignored = invalid = closed_count = open_count = 0

    for entity in doc.modelspace():
        kind = entity.dxftype()
        if kind not in SUPPORTED_ENTITY_TYPES:
            ignored += 1
            ignored_by_type[kind] = ignored_by_type.get(kind, 0) + 1
            continue
        entity_counts[kind] = entity_counts.get(kind, 0) + 1
        try:
            dxf_path = make_path(entity)
            points_raw = list(dxf_path.flattening(distance=flatten_distance, segments=8))
            if len(points_raw) < 2:
                invalid += 1
                warnings.append(f"موجودیت {kind} با handle={entity.dxf.handle} نقطهٔ کافی ندارد.")
                continue
            z = [float(p.z) * scale for p in points_raw]
            if max(z) - min(z) > max(curve_tolerance_mm, 1e-5):
                invalid += 1
                warnings.append(f"موجودیت {kind} با handle={entity.dxf.handle} هم‌صفحه نیست.")
                continue
            pts = [(float(p.x)*scale, float(p.y)*scale) for p in points_raw]
            if dxf_path.is_closed:
                if len(pts) < 4:
                    invalid += 1
                    continue
                if _dist(pts[0], pts[-1]) > max(join_tolerance_mm, 1e-8):
                    pts.append(pts[0])
                else:
                    pts[-1] = pts[0]
                poly = Polygon(pts)
                if poly.is_empty or poly.area <= 0 or not poly.is_valid:
                    invalid += 1
                    warnings.append(f"هندسهٔ بستهٔ {kind} با handle={entity.dxf.handle} نامعتبر/خودمتقاطع است.")
                    continue
                polygons.append(poly)
                poly_handles.append([entity.dxf.handle])
                poly_sources.append("closed")
                closed_count += 1
            else:
                open_count += 1
                open_paths.append({"points": pts, "handle": entity.dxf.handle, "kind": kind})
        except Exception as exc:
            invalid += 1
            warnings.append(f"پردازش {kind} با handle={entity.dxf.get('handle', '?')} ناموفق بود: {exc}")

    for kind, count in sorted(ignored_by_type.items()):
        if kind in ANNOTATION_ENTITY_TYPES:
            notes.append(f"{count} موجودیت {kind} (حاشیه‌نویسی/غیرهندسی) نادیده گرفته شد.")
        else:
            warnings.append(
                f"{count} موجودیت {kind} پشتیبانی نمی‌شود و در مساحت و پیش‌نمایش لحاظ نشده است."
            )
    timings["entities_ms"] = (perf_counter() - t_entities) * 1000

    t_assemble = perf_counter()
    rejected_paths: list[dict[str, Any]] = []
    assembled_polys, assembled_count, rejected_open, assembled_handles = _assemble_open_paths(
        open_paths, join_tolerance_mm, flatten_distance, warnings, rejected_paths)
    polygons.extend(assembled_polys)
    poly_handles.extend(assembled_handles)
    poly_sources.extend(["assembled"] * len(assembled_polys))
    timings["assemble_ms"] = (perf_counter() - t_assemble) * 1000

    t_nest = perf_counter()
    polygons, poly_handles, poly_sources, duplicates = _dedupe_polygons(
        polygons, poly_handles, poly_sources)
    if duplicates:
        notes.append(f"{duplicates} کانتور کاملاً منطبق (تکراری) یافت شد؛ در محاسبه فقط یک‌بار لحاظ شد.")

    contours: list[ContourInfo] = []
    area = gross = 0.0
    bbox: list[float] | None = None
    if polygons:
        # یافتن کوچک‌ترین والدِ دربرگیرنده برای هر کانتور؛ تماس مرزی را تو‌در‌تو حساب نمی‌کنیم.
        parents: list[int | None] = [None] * len(polygons)
        for i, child in enumerate(polygons):
            possible = [j for j, parent in enumerate(polygons)
                        if i != j and parent.area > child.area and child.within(parent)]
            if possible:
                parents[i] = min(possible, key=lambda j: polygons[j].area)
        children: dict[int, list[int]] = {i: [] for i in range(len(polygons))}
        roots = []
        for i, parent in enumerate(parents):
            (roots if parent is None else children[parent]).append(i)

        depths = [0] * len(polygons)
        for i in range(len(polygons)):
            node, depth = parents[i], 0
            while node is not None:
                depth += 1
                node = parents[node]
            depths[i] = depth

        def material_for(index: int):
            child_shapes = [material_for(child) for child in children[index]]
            return polygons[index] if not child_shapes else polygons[index].difference(unary_union(child_shapes))
        try:
            material = unary_union([material_for(root) for root in roots])
            gross_shape = unary_union([polygons[r] for r in roots])
        except Exception as exc:
            raise DXFAreaError(f"ترکیب کانتورها ناموفق بود: {exc}", stage="area") from exc
        area = float(material.area)
        gross = float(gross_shape.area)

        # بررسی هم‌پوشانی جزئی: کانتورهایی که نه تو‌در‌تو هستند و نه جدا.
        if len(polygons) <= 3000:
            try:
                from shapely import STRtree
                tree = STRtree(polygons)
                pairs = tree.query(polygons, predicate="overlaps")
                overlap_pairs = int(len({(min(a, b), max(a, b)) for a, b in zip(*pairs.tolist()) if a != b}))
            except Exception:
                overlap_pairs = 0
            if overlap_pairs:
                warnings.append(
                    f"{overlap_pairs} جفت کانتور هم‌پوشانی جزئی دارند (نه تو‌در‌تو، نه جدا)؛ "
                    "ناحیهٔ مشترک در اجتماع ماده یک‌بار لحاظ شده است. ساختار نقشه را بررسی کنید."
                )

        for i, poly in enumerate(polygons):
            contours.append(ContourInfo(
                points=[(float(x), float(y)) for x, y in poly.exterior.coords],
                area=float(poly.area), depth=depths[i],
                source=poly_sources[i], handles=poly_handles[i]))
        minx = min(p.bounds[0] for p in polygons); miny = min(p.bounds[1] for p in polygons)
        maxx = max(p.bounds[2] for p in polygons); maxy = max(p.bounds[3] for p in polygons)
        bbox = [minx, miny, maxx, maxy]
    timings["nesting_ms"] = (perf_counter() - t_nest) * 1000
    timings["total_ms"] = (perf_counter() - t_start) * 1000

    return GeometryAnalysis(
        file_name=path.name, drawing_unit=unit_name, unit_to_mm=scale, unit_known=unit_known,
        contours=contours, rejected_paths=rejected_paths, area=area, gross_area=gross, bbox=bbox,
        closed_entities=closed_count, assembled_contours=assembled_count,
        open_entities=open_count, ignored_entities=ignored,
        invalid_entities=invalid + rejected_open,
        entity_counts=entity_counts, ignored_by_type=ignored_by_type,
        warnings=warnings, notes=notes, timings_ms=timings)


def calculate_dxf_area(file_path: str | FilePath, *, unit_override: str | None = None,
                       curve_tolerance_mm: float = 0.00001,
                       join_tolerance_mm: float = 0.02) -> AreaResult:
    """مساحت خالص Model Space را محاسبه می‌کند؛ خروجی mm²."""
    analysis = analyze_dxf_geometry(
        file_path, unit_override=unit_override, require_unit=True,
        curve_tolerance_mm=curve_tolerance_mm, join_tolerance_mm=join_tolerance_mm)
    if not analysis.contours:
        raise DXFAreaError("هیچ کانتور بسته و قابل‌محاسبه‌ای در Model Space پیدا نشد.", stage="contours")
    area = analysis.area
    if not math.isfinite(area) or area <= 0:
        raise DXFAreaError("مساحت خالص صفر یا نامعتبر شد؛ ساختار کانتورها را بررسی کنید.", stage="area")
    return AreaResult(
        analysis.file_name, analysis.drawing_unit, analysis.unit_to_mm, area,
        analysis.closed_entities, analysis.assembled_contours, analysis.open_entities,
        analysis.ignored_entities, analysis.invalid_entities, analysis.warnings,
        notes=analysis.notes,
        gross_area_mm2=analysis.gross_area,
        void_area_mm2=max(analysis.gross_area - area, 0.0),
        outer_count=sum(1 for c in analysis.contours if c.role == "outer"),
        hole_count=sum(1 for c in analysis.contours if c.role == "hole"),
        island_count=sum(1 for c in analysis.contours if c.role == "island"),
        max_depth=max(c.depth for c in analysis.contours),
        bbox_mm=analysis.bbox,
        entity_counts=analysis.entity_counts, ignored_by_type=analysis.ignored_by_type,
        timings_ms=analysis.timings_ms)
