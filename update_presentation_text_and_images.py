from __future__ import annotations

from pathlib import Path
from random import Random

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt


PPT_PATH = Path(r"D:\sn\Social_Nest_Кизима_ДИ_Презентация (2).pptx")
ASSETS_DIR = Path(r"D:\sn\generated_ppt_assets")


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = []
    if bold:
        candidates.extend(
            [
                r"C:\Windows\Fonts\bahnschrift.ttf",
                r"C:\Windows\Fonts\segoeuib.ttf",
                r"C:\Windows\Fonts\arialbd.ttf",
            ]
        )
    else:
        candidates.extend(
            [
                r"C:\Windows\Fonts\bahnschrift.ttf",
                r"C:\Windows\Fonts\segoeui.ttf",
                r"C:\Windows\Fonts\arial.ttf",
            ]
        )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _vertical_gradient(img: Image.Image, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> None:
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))


def _create_before_image(path: Path) -> None:
    w, h = 1600, 1200
    img = Image.new("RGB", (w, h), (22, 18, 24))
    _vertical_gradient(img, (36, 24, 36), (18, 12, 20))
    draw = ImageDraw.Draw(img, "RGBA")
    rnd = Random(42)

    for _ in range(24):
        x = rnd.randint(0, w)
        y = rnd.randint(0, h)
        r = rnd.randint(30, 120)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(240, 80, 120, rnd.randint(18, 36)))

    for i in range(6):
        x = 120 + i * 230
        y = 170 + (i % 2) * 80
        draw.rounded_rectangle((x, y, x + 280, y + 180), radius=24, fill=(58, 46, 58, 230), outline=(255, 130, 160, 190), width=4)
        draw.rectangle((x + 18, y + 22, x + 262, y + 45), fill=(255, 120, 150, 120))
        draw.line((x + 24, y + 80, x + 240, y + 80), fill=(255, 190, 210, 160), width=5)
        draw.line((x + 24, y + 112, x + 208, y + 112), fill=(255, 190, 210, 120), width=4)

    arrows = [
        ((220, 980), (720, 230)),
        ((1260, 960), (760, 240)),
        ((280, 320), (1310, 880)),
    ]
    for start, end in arrows:
        draw.line((*start, *end), fill=(255, 88, 120, 220), width=10)
        draw.polygon(
            [
                (end[0], end[1]),
                (end[0] - 30, end[1] - 18),
                (end[0] - 12, end[1] + 24),
            ],
            fill=(255, 92, 140, 230),
        )

    title_font = _load_font(82, bold=True)
    sub_font = _load_font(38, bold=False)
    draw.text((72, 30), "БЫЛО", font=title_font, fill=(255, 176, 196, 255))
    draw.text((72, 1120), "Разрозненные сервисы и ручная рутина", font=sub_font, fill=(255, 210, 220, 240))

    img.save(path, "PNG")


def _create_after_image(path: Path) -> None:
    w, h = 1600, 1200
    img = Image.new("RGB", (w, h), (8, 24, 40))
    _vertical_gradient(img, (8, 36, 64), (6, 16, 28))
    draw = ImageDraw.Draw(img, "RGBA")

    for i in range(28):
        alpha = 24 + (i % 6) * 6
        r = 40 + i * 16
        draw.ellipse((800 - r, 570 - r, 800 + r, 570 + r), outline=(0, 230, 255, alpha), width=2)

    draw.rounded_rectangle((460, 330, 1140, 820), radius=34, fill=(12, 55, 96, 230), outline=(0, 255, 255, 210), width=6)
    draw.rectangle((500, 380, 1100, 430), fill=(0, 200, 255, 120))
    draw.rectangle((540, 500, 760, 760), fill=(0, 255, 255, 90))
    draw.rectangle((800, 500, 1060, 580), fill=(0, 150, 255, 120))
    draw.rectangle((800, 620, 1060, 760), fill=(0, 240, 255, 80))

    nodes = [
        ("VK", (260, 260)),
        ("TG", (1340, 260)),
        ("YT", (260, 910)),
        ("X", (1340, 910)),
        ("FB", (800, 180)),
        ("LI", (800, 980)),
    ]
    label_font = _load_font(42, bold=True)
    for label, (cx, cy) in nodes:
        draw.line((cx, cy, 800, 570), fill=(0, 255, 255, 160), width=5)
        draw.ellipse((cx - 74, cy - 74, cx + 74, cy + 74), fill=(0, 74, 122, 240), outline=(0, 255, 255, 230), width=4)
        tw = draw.textlength(label, font=label_font)
        draw.text((cx - tw / 2, cy - 22), label, font=label_font, fill=(210, 255, 255, 255))

    title_font = _load_font(82, bold=True)
    sub_font = _load_font(38, bold=False)
    draw.text((72, 30), "СТАЛО", font=title_font, fill=(164, 255, 255, 255))
    draw.text((72, 1120), "Единая платформа Social Nest", font=sub_font, fill=(200, 255, 255, 235))

    img.save(path, "PNG")


def _create_actions_image(path: Path) -> None:
    w, h = 1600, 1200
    img = Image.new("RGB", (w, h), (14, 26, 34))
    _vertical_gradient(img, (12, 34, 44), (8, 18, 28))
    draw = ImageDraw.Draw(img, "RGBA")

    panel = (130, 170, 930, 1020)
    draw.rounded_rectangle(panel, radius=34, fill=(24, 52, 66, 235), outline=(0, 198, 255, 210), width=5)

    steps = [
        "Пилот на первых клиентах",
        "Сбор KPI и обратной связи",
        "Доработка автопилота и AI",
        "Масштабирование продаж",
    ]
    font_title = _load_font(74, bold=True)
    font_body = _load_font(38, bold=False)
    font_step = _load_font(36, bold=False)

    draw.text((72, 32), "ДЕЙСТВИЯ", font=font_title, fill=(170, 242, 255, 255))

    y = 280
    for step in steps:
        draw.rounded_rectangle((190, y, 250, y + 60), radius=12, fill=(0, 220, 255, 180))
        draw.line((205, y + 32, 224, y + 49), fill=(6, 24, 34, 255), width=6)
        draw.line((224, y + 49, 244, y + 16), fill=(6, 24, 34, 255), width=6)
        draw.text((275, y + 8), step, font=font_step, fill=(220, 250, 255, 245))
        y += 170

    graph_origin = (1040, 930)
    points = [(1040, 930), (1150, 790), (1270, 750), (1390, 560), (1490, 440)]
    draw.line(points, fill=(0, 255, 255, 230), width=10)
    for x, y in points:
        draw.ellipse((x - 16, y - 16, x + 16, y + 16), fill=(0, 255, 255, 240))
    draw.polygon([(1490, 440), (1450, 454), (1474, 490)], fill=(0, 255, 255, 240))

    draw.polygon([(1120, 330), (1160, 440), (1126, 440), (1126, 520), (1114, 520), (1114, 440), (1080, 440)], fill=(255, 170, 50, 255))
    draw.ellipse((1105, 520, 1135, 550), fill=(160, 220, 255, 255))
    draw.rectangle((1108, 550, 1132, 580), fill=(200, 235, 255, 255))
    draw.polygon([(1110, 582), (1120, 612), (1130, 582)], fill=(180, 220, 255, 255))

    draw.text((980, 1010), "Рост поэтапно и управляемо", font=font_body, fill=(190, 245, 255, 240))

    img.save(path, "PNG")


def _set_text(slide, shape_idx: int, text: str) -> None:
    slide.shapes[shape_idx].text = text


def _add_caption(slide, left, top, width, height, text: str) -> None:
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.text = text
    p.alignment = PP_ALIGN.CENTER
    run = p.runs[0]
    run.font.name = "DejaVu Sans"
    run.font.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(255, 255, 255)


def update_presentation() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    before_path = ASSETS_DIR / "social_nest_before.png"
    after_path = ASSETS_DIR / "social_nest_after.png"
    actions_path = ASSETS_DIR / "social_nest_actions.png"

    _create_before_image(before_path)
    _create_after_image(after_path)
    _create_actions_image(actions_path)

    prs = Presentation(str(PPT_PATH))

    # Slide 1
    _set_text(
        prs.slides[0],
        24,
        "Social Nest — платформа управления контентом, коммуникацией и аналитикой в социальных сетях",
    )

    # Slide 2
    _set_text(
        prs.slides[1],
        28,
        "Командам и предпринимателям приходится вести контент сразу в VK, Telegram, YouTube, X, Facebook, LinkedIn и других каналах. Для каждой площадки — отдельные входы, форматы, календари и отчеты.",
    )
    _set_text(
        prs.slides[1],
        29,
        "Из-за постоянных переключений между сервисами теряются комментарии, задерживаются ответы и растут затраты времени на каждую публикацию.",
    )
    _set_text(
        prs.slides[1],
        30,
        "Актуальность проблемы подтверждается ростом числа каналов и требований к скорости контента: без единой системы сложно масштабировать SMM и удерживать качество коммуникации.",
    )

    # Slide 3
    _set_text(
        prs.slides[2],
        24,
        "Объект инициативы — полный цикл работы с контентом: подготовка, публикация, ответы аудитории, аналитика и командное согласование.",
    )
    _set_text(
        prs.slides[2],
        25,
        "Критичные факторы: ручной кросспостинг, несвязанные inbox-ленты, разрозненные отчеты, отсутствие рекомендаций по времени постинга и высокая доля рутины.",
    )
    _set_text(
        prs.slides[2],
        26,
        "Ключевые носители проблемы: SMM-менеджеры, агентства, владельцы малого бизнеса, фрилансеры и контент-команды, которым нужна скорость без потери качества.",
    )

    # Slide 4
    _set_text(
        prs.slides[3],
        24,
        "Social Nest объединяет ключевые процессы в одном интерфейсе:\n• кросспостинг и отложенные публикации\n• единый inbox и мониторинг упоминаний\n• AI-генерация текста, идей и хэштегов\n• календарь, шаблоны и автопилот кампаний\n• аналитика, отчеты и рекомендации по времени",
    )
    _set_text(
        prs.slides[3],
        25,
        "После внедрения снижается объем ручного труда, ускоряется выпуск контента и появляется прозрачная метрика эффективности по каждой площадке.",
    )
    _set_text(
        prs.slides[3],
        26,
        "Проблема решается за счет централизации и автоматизации: команда работает в одной системе, быстрее принимает решения и масштабирует результат.",
    )

    # Slide 5
    _set_text(
        prs.slides[4],
        22,
        "Ожидаемые результаты внедрения:\n• экономия времени на операционные задачи в 3-5 раз\n• рост вовлеченности на 20-40% за счет data-driven публикаций\n• снижение потерь лидов благодаря единому inbox\n• ускорение подготовки контента через AI и шаблоны",
    )
    _set_text(
        prs.slides[4],
        23,
        "Метрики результативности:\n• 1000+ пользователей за первый год\n• 2500+ подключенных сообществ и каналов\n• сокращение цикла публикации: с 10 часов до 2-3 часов в неделю\n• доля публикаций через автопилот и AI-инструменты\n• конверсия из trial в платный тариф\n• retention и NPS как индикаторы ценности продукта",
    )

    # Slide 6
    _set_text(
        prs.slides[5],
        22,
        "Уже есть:\n• рабочий MVP (FastAPI + web-интерфейс)\n• модули постинга, календаря, аналитики, inbox и упоминаний\n• AI-функции: генерация, адаптация, идеи и хэштеги\n• командные сценарии, шаблоны, интеграции и отчеты",
    )
    _set_text(
        prs.slides[5],
        23,
        "Требуется:\n• продакшен-интеграции и стабильные API-ключи соцсетей\n• масштабируемая инфраструктура и мониторинг\n• юридический контур: оферта, политика данных, безопасность\n• маркетинговый бюджет на запуск и growth-каналы",
    )

    # Slide 7
    _set_text(
        prs.slides[6],
        24,
        "На рынке уже есть решения: SMMplanner, Postmypost, LiveDune и другие платформы управления соцсетями.",
    )
    _set_text(
        prs.slides[6],
        25,
        "Успешные практики конкурентов: отложенный постинг, базовая аналитика, частичный кросспостинг и регулярные отчеты.",
    )
    _set_text(
        prs.slides[6],
        26,
        "Что остается нерешенным: сквозной AI-контур, единый цикл «контент → публикация → inbox → аналитика» и доступная цена для малого бизнеса. Social Nest закрывает этот разрыв.",
    )

    # Slide 8
    _set_text(
        prs.slides[7],
        22,
        "С минимальными затратами команда уже может:\n• развивать архитектуру и API-слой\n• улучшать UX ключевых сценариев\n• тестировать интеграции на sandbox-ключах\n• настраивать AI и шаблоны под типовые задачи",
    )
    _set_text(
        prs.slides[7],
        23,
        "Максимально быстро: запустить пилотный контур на 20-30 пользователей и собрать обратную связь по KPI (время, вовлеченность, удержание).",
    )
    _set_text(
        prs.slides[7],
        25,
        "Приоритет №1: стабилизировать путь «создать пост → запланировать → опубликовать → обработать входящие → получить аналитику».",
    )

    # Slide 9: generated visuals
    s9 = prs.slides[8]
    slots = [s9.shapes[28], s9.shapes[29], s9.shapes[30]]
    pics = [before_path, after_path, actions_path]
    for slot, pic in zip(slots, pics):
        s9.shapes.add_picture(str(pic), slot.left, slot.top, slot.width, slot.height)

    _add_caption(
        s9,
        Inches(0.45),
        Inches(6.65),
        Inches(4.1),
        Inches(0.5),
        "До: ручные процессы и хаос",
    )
    _add_caption(
        s9,
        Inches(5.25),
        Inches(6.65),
        Inches(4.1),
        Inches(0.5),
        "После: единый центр Social Nest",
    )
    _add_caption(
        s9,
        Inches(10.0),
        Inches(6.65),
        Inches(3.3),
        Inches(0.5),
        "Действия: пилот → рост",
    )

    prs.save(str(PPT_PATH))


if __name__ == "__main__":
    update_presentation()
