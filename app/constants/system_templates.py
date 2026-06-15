
from app.models.enums import Platform, TemplateCategory
from app.models.template import Placeholder, Template

SYSTEM_TEMPLATES: list[Template] = [
    # ==================== SELLING ====================
    Template(
        id="sys-sell-01",
        title="Классический продающий",
        content=(
            "🔥 {{hook}}\n\n"
            "{{product}} — это именно то, что вам нужно, если вы хотите {{benefit}}.\n\n"
            "✅ {{feature_1}}\n✅ {{feature_2}}\n✅ {{feature_3}}\n\n"
            "{{social_proof}}\n\n"
            "👉 {{cta}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.SELLING,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK],
        placeholders=[
            Placeholder(key="hook", label="Цепляющий заголовок"),
            Placeholder(key="product", label="Название продукта"),
            Placeholder(key="benefit", label="Главная выгода"),
            Placeholder(key="feature_1", label="Преимущество 1"),
            Placeholder(key="feature_2", label="Преимущество 2"),
            Placeholder(key="feature_3", label="Преимущество 3", required=False),
            Placeholder(key="social_proof", label="Социальное доказательство", required=False),
            Placeholder(key="cta", label="Призыв к действию"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-sell-02",
        title="Ограниченное предложение",
        content=(
            "⏰ ТОЛЬКО {{duration}}!\n\n"
            "{{product}} со скидкой {{discount}}%\n\n"
            "Было: {{old_price}}\nСтало: {{new_price}}\n\n"
            "{{reason}}\n\n"
            "🔗 {{cta}}\n\n#скидка #акция {{hashtags}}"
        ),
        category=TemplateCategory.SELLING,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="duration", label="Срок акции (напр. '3 дня')"),
            Placeholder(key="product", label="Название продукта"),
            Placeholder(key="discount", label="Размер скидки (%)"),
            Placeholder(key="old_price", label="Старая цена"),
            Placeholder(key="new_price", label="Новая цена"),
            Placeholder(key="reason", label="Причина акции", required=False),
            Placeholder(key="cta", label="Призыв к действию"),
            Placeholder(key="hashtags", label="Доп. хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-sell-03",
        title="Отзыв + продажа",
        content=(
            "💬 «{{testimonial}}»\n— {{author}}\n\n"
            "{{product}} помогает {{benefit}}.\n\n"
            "Уже {{users_count}}+ довольных клиентов!\n\n"
            "👉 {{cta}}"
        ),
        category=TemplateCategory.SELLING,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="testimonial", label="Текст отзыва"),
            Placeholder(key="author", label="Автор отзыва"),
            Placeholder(key="product", label="Название продукта"),
            Placeholder(key="benefit", label="Какую проблему решает"),
            Placeholder(key="users_count", label="Количество клиентов"),
            Placeholder(key="cta", label="Призыв к действию"),
        ],
        is_system=True,
    ),

    # ==================== INFORMATIONAL ====================
    Template(
        id="sys-info-01",
        title="Полезные советы (список)",
        content=(
            "📌 {{count}} {{topic_plural}} которые {{benefit}}\n\n"
            "1️⃣ {{tip_1}}\n2️⃣ {{tip_2}}\n3️⃣ {{tip_3}}\n"
            "4️⃣ {{tip_4}}\n5️⃣ {{tip_5}}\n\n"
            "Сохрани, чтобы не потерять! 🔖\n\n{{hashtags}}"
        ),
        category=TemplateCategory.INFORMATIONAL,
        platforms=[Platform.INSTAGRAM, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="count", label="Количество советов"),
            Placeholder(key="topic_plural", label="Тема (мн. число, напр. 'советов')"),
            Placeholder(key="benefit", label="Какая польза"),
            Placeholder(key="tip_1", label="Совет 1"),
            Placeholder(key="tip_2", label="Совет 2"),
            Placeholder(key="tip_3", label="Совет 3"),
            Placeholder(key="tip_4", label="Совет 4", required=False),
            Placeholder(key="tip_5", label="Совет 5", required=False),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-info-02",
        title="Разрушение мифа",
        content=(
            "❌ МИФ: {{myth}}\n\n"
            "✅ ПРАВДА: {{truth}}\n\n"
            "{{explanation}}\n\n"
            "А вы знали об этом? Напишите в комментариях 👇\n\n{{hashtags}}"
        ),
        category=TemplateCategory.INFORMATIONAL,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="myth", label="Распространённый миф"),
            Placeholder(key="truth", label="Как на самом деле"),
            Placeholder(key="explanation", label="Подробное объяснение"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== ENTERTAINING ====================
    Template(
        id="sys-fun-01",
        title="Опрос / Голосование",
        content=(
            "🤔 {{question}}\n\n"
            "A) {{option_a}}\nB) {{option_b}}\nC) {{option_c}}\n\n"
            "Пишите свой ответ в комментариях! 👇\n\n{{hashtags}}"
        ),
        category=TemplateCategory.ENTERTAINING,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="question", label="Вопрос"),
            Placeholder(key="option_a", label="Вариант A"),
            Placeholder(key="option_b", label="Вариант B"),
            Placeholder(key="option_c", label="Вариант C", required=False),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-fun-02",
        title="Это или то",
        content=(
            "{{emoji_1}} {{option_1}} или {{emoji_2}} {{option_2}}?\n\n"
            "Я выбираю {{my_choice}} потому что {{reason}} 😄\n\n"
            "А что выберете вы? ⬇️\n\n{{hashtags}}"
        ),
        category=TemplateCategory.ENTERTAINING,
        platforms=[Platform.INSTAGRAM, Platform.TWITTER, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="emoji_1", label="Эмодзи 1", default_value="☕"),
            Placeholder(key="option_1", label="Вариант 1"),
            Placeholder(key="emoji_2", label="Эмодзи 2", default_value="🍵"),
            Placeholder(key="option_2", label="Вариант 2"),
            Placeholder(key="my_choice", label="Ваш выбор"),
            Placeholder(key="reason", label="Причина"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== ANNOUNCEMENTS ====================
    Template(
        id="sys-ann-01",
        title="Анонс события",
        content=(
            "🎉 {{event_name}}\n\n"
            "📅 Дата: {{date}}\n⏰ Время: {{time}}\n📍 Место: {{location}}\n\n"
            "{{description}}\n\n"
            "Что вас ждёт:\n✨ {{highlight_1}}\n✨ {{highlight_2}}\n✨ {{highlight_3}}\n\n"
            "👉 {{cta}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.ANNOUNCEMENTS,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="event_name", label="Название события"),
            Placeholder(key="date", label="Дата"),
            Placeholder(key="time", label="Время"),
            Placeholder(key="location", label="Место проведения"),
            Placeholder(key="description", label="Описание"),
            Placeholder(key="highlight_1", label="Фишка 1"),
            Placeholder(key="highlight_2", label="Фишка 2"),
            Placeholder(key="highlight_3", label="Фишка 3", required=False),
            Placeholder(key="cta", label="Призыв к действию"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-ann-02",
        title="Запуск продукта",
        content=(
            "🚀 Встречайте: {{product}}!\n\n"
            "Мы работали над этим {{duration}} и наконец готовы показать результат.\n\n"
            "Что нового:\n🔹 {{feature_1}}\n🔹 {{feature_2}}\n🔹 {{feature_3}}\n\n"
            "{{special_offer}}\n\n"
            "👉 {{cta}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.ANNOUNCEMENTS,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TWITTER, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="product", label="Название продукта"),
            Placeholder(key="duration", label="Сколько работали (напр. '6 месяцев')"),
            Placeholder(key="feature_1", label="Новая фича 1"),
            Placeholder(key="feature_2", label="Новая фича 2"),
            Placeholder(key="feature_3", label="Новая фича 3"),
            Placeholder(key="special_offer", label="Спецпредложение на запуск", required=False),
            Placeholder(key="cta", label="Призыв к действию"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== TESTIMONIALS ====================
    Template(
        id="sys-test-01",
        title="Отзыв клиента",
        content=(
            "⭐⭐⭐⭐⭐\n\n"
            "«{{testimonial}}»\n\n"
            "— {{author}}, {{author_role}}\n\n"
            "Спасибо за доверие! 🙏\n\n"
            "{{cta}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.TESTIMONIALS,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="testimonial", label="Текст отзыва"),
            Placeholder(key="author", label="Имя клиента"),
            Placeholder(key="author_role", label="Должность / компания", required=False),
            Placeholder(key="cta", label="Призыв к действию", required=False),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== BEHIND THE SCENES ====================
    Template(
        id="sys-bts-01",
        title="За кулисами / Процесс",
        content=(
            "🎬 За кулисами: {{topic}}\n\n"
            "{{story}}\n\n"
            "Что вам интереснее увидеть в следующий раз? 👇\n\n{{hashtags}}"
        ),
        category=TemplateCategory.BEHIND_SCENES,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="topic", label="О чём закулисье"),
            Placeholder(key="story", label="Рассказ / описание процесса"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== EDUCATIONAL ====================
    Template(
        id="sys-edu-01",
        title="Twitter Thread / Тред",
        content=(
            "🧵 {{title}}\n\n"
            "1/ {{point_1}}\n\n"
            "2/ {{point_2}}\n\n"
            "3/ {{point_3}}\n\n"
            "4/ {{point_4}}\n\n"
            "5/ {{conclusion}}\n\n"
            "♻️ Ретвитни, если было полезно!"
        ),
        category=TemplateCategory.EDUCATIONAL,
        platforms=[Platform.TWITTER],
        placeholders=[
            Placeholder(key="title", label="Заголовок треда"),
            Placeholder(key="point_1", label="Пункт 1"),
            Placeholder(key="point_2", label="Пункт 2"),
            Placeholder(key="point_3", label="Пункт 3"),
            Placeholder(key="point_4", label="Пункт 4", required=False),
            Placeholder(key="conclusion", label="Вывод"),
        ],
        is_system=True,
    ),
    Template(
        id="sys-edu-02",
        title="Пошаговая инструкция",
        content=(
            "📝 Как {{goal}} за {{steps_count}} шагов:\n\n"
            "Шаг 1: {{step_1}}\n"
            "Шаг 2: {{step_2}}\n"
            "Шаг 3: {{step_3}}\n"
            "Шаг 4: {{step_4}}\n"
            "Шаг 5: {{step_5}}\n\n"
            "💡 Лайфхак: {{lifehack}}\n\n"
            "Сохраняй 🔖 и делись с друзьями!\n\n{{hashtags}}"
        ),
        category=TemplateCategory.EDUCATIONAL,
        platforms=[Platform.INSTAGRAM, Platform.TELEGRAM, Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="goal", label="Цель (напр. 'настроить рекламу')"),
            Placeholder(key="steps_count", label="Количество шагов"),
            Placeholder(key="step_1", label="Шаг 1"),
            Placeholder(key="step_2", label="Шаг 2"),
            Placeholder(key="step_3", label="Шаг 3"),
            Placeholder(key="step_4", label="Шаг 4", required=False),
            Placeholder(key="step_5", label="Шаг 5", required=False),
            Placeholder(key="lifehack", label="Бонусный совет", required=False),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== MOTIVATIONAL ====================
    Template(
        id="sys-mot-01",
        title="Мотивационная цитата",
        content=(
            "💪 «{{quote}}»\n\n"
            "— {{author}}\n\n"
            "{{reflection}}\n\n"
            "Согласны? ❤️ — да, 🔥 — нет\n\n{{hashtags}}"
        ),
        category=TemplateCategory.MOTIVATIONAL,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="quote", label="Цитата"),
            Placeholder(key="author", label="Автор"),
            Placeholder(key="reflection", label="Ваши мысли по теме", required=False),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-mot-02",
        title="История успеха",
        content=(
            "📈 От {{from_state}} до {{to_state}}\n\n"
            "{{timeframe}} назад я {{starting_point}}.\n\n"
            "Что я сделал:\n1. {{action_1}}\n2. {{action_2}}\n3. {{action_3}}\n\n"
            "Результат: {{result}}\n\n"
            "Главный урок: {{lesson}}\n\n"
            "Поделитесь своей историей в комментариях 👇\n\n{{hashtags}}"
        ),
        category=TemplateCategory.MOTIVATIONAL,
        platforms=[Platform.INSTAGRAM, Platform.LINKEDIN, Platform.FACEBOOK],
        placeholders=[
            Placeholder(key="from_state", label="Начальное состояние"),
            Placeholder(key="to_state", label="Текущее состояние"),
            Placeholder(key="timeframe", label="Сколько времени прошло"),
            Placeholder(key="starting_point", label="С чего начинали"),
            Placeholder(key="action_1", label="Действие 1"),
            Placeholder(key="action_2", label="Действие 2"),
            Placeholder(key="action_3", label="Действие 3"),
            Placeholder(key="result", label="Результат"),
            Placeholder(key="lesson", label="Главный урок"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== SEASONAL ====================
    Template(
        id="sys-sea-01",
        title="Праздничное поздравление",
        content=(
            "🎄 {{greeting}}!\n\n"
            "{{message}}\n\n"
            "{{wish}}\n\n"
            "С праздником! {{emoji}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.SEASONAL,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="greeting", label="Поздравление"),
            Placeholder(key="message", label="Основной текст"),
            Placeholder(key="wish", label="Пожелание"),
            Placeholder(key="emoji", label="Эмодзи праздника", default_value="🎉"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),
    Template(
        id="sys-sea-02",
        title="Сезонная акция",
        content=(
            "{{season_emoji}} {{season_name}} — лучшее время для {{action}}!\n\n"
            "Специально для вас:\n🎁 {{offer_1}}\n🎁 {{offer_2}}\n\n"
            "Действует до {{deadline}}\n\n"
            "👉 {{cta}}\n\n{{hashtags}}"
        ),
        category=TemplateCategory.SEASONAL,
        platforms=[Platform.INSTAGRAM, Platform.FACEBOOK, Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="season_emoji", label="Эмодзи сезона", default_value="🌸"),
            Placeholder(key="season_name", label="Название сезона/праздника"),
            Placeholder(key="action", label="Что делать"),
            Placeholder(key="offer_1", label="Предложение 1"),
            Placeholder(key="offer_2", label="Предложение 2"),
            Placeholder(key="deadline", label="Дедлайн"),
            Placeholder(key="cta", label="Призыв к действию"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== STORIES ====================
    Template(
        id="sys-story-01",
        title="Сторис с вопросом",
        content=(
            "{{question}}\n\n"
            "Ответь в сообщениях! 💬"
        ),
        category=TemplateCategory.STORIES,
        platforms=[Platform.INSTAGRAM],
        placeholders=[
            Placeholder(key="question", label="Вопрос для аудитории"),
        ],
        is_system=True,
    ),
    Template(
        id="sys-story-02",
        title="Сторис-анонс поста",
        content=(
            "🆕 Новый пост!\n\n"
            "{{teaser}}\n\n"
            "Читай в ленте 👆"
        ),
        category=TemplateCategory.STORIES,
        platforms=[Platform.INSTAGRAM],
        placeholders=[
            Placeholder(key="teaser", label="Тизер поста"),
        ],
        is_system=True,
    ),

    # ==================== LinkedIn-specific ====================
    Template(
        id="sys-lin-01",
        title="LinkedIn экспертный пост",
        content=(
            "{{hook}}\n\n"
            "За {{experience}} в {{industry}} я понял одну вещь:\n\n"
            "{{insight}}\n\n"
            "Вот что я рекомендую:\n\n"
            "→ {{rec_1}}\n→ {{rec_2}}\n→ {{rec_3}}\n\n"
            "{{conclusion}}\n\n"
            "Согласны? Делитесь своим опытом в комментариях.\n\n"
            "{{hashtags}}"
        ),
        category=TemplateCategory.EDUCATIONAL,
        platforms=[Platform.LINKEDIN],
        placeholders=[
            Placeholder(key="hook", label="Цепляющее начало"),
            Placeholder(key="experience", label="Сколько лет опыта"),
            Placeholder(key="industry", label="Индустрия"),
            Placeholder(key="insight", label="Ключевой инсайт"),
            Placeholder(key="rec_1", label="Рекомендация 1"),
            Placeholder(key="rec_2", label="Рекомендация 2"),
            Placeholder(key="rec_3", label="Рекомендация 3"),
            Placeholder(key="conclusion", label="Заключение"),
            Placeholder(key="hashtags", label="Хештеги", required=False),
        ],
        is_system=True,
    ),

    # ==================== Telegram-specific ====================
    Template(
        id="sys-tg-01",
        title="Telegram пост с кнопкой",
        content=(
            "{{title}}\n\n"
            "{{content}}\n\n"
            "{{details}}\n\n"
            "🔗 {{link}}"
        ),
        category=TemplateCategory.INFORMATIONAL,
        platforms=[Platform.TELEGRAM],
        placeholders=[
            Placeholder(key="title", label="Заголовок (жирный)"),
            Placeholder(key="content", label="Основной текст"),
            Placeholder(key="details", label="Детали", required=False),
            Placeholder(key="link", label="Ссылка"),
        ],
        is_system=True,
    ),
]
