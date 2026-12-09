"""Source of the Muqran QA evaluation set; writes muqran_qa_v1.jsonl.

Each question carries verbatim evidence spans from the corpus. Relevance is
defined by "the retrieved chunk is from this document and contains this
span", so labels stay valid whatever chunking strategy is used.

    uv run python -m eval.datasets.build_muqran_qa
"""

import json
from pathlib import Path

OUTPUT = Path(__file__).with_name("muqran_qa_v1.jsonl")
AS_OF = "2026-12-09"

EMPLOYEE = ["all_employees"]

# (category, language, question, expected_answer, evidence, options)
# evidence: list of (external_id, verbatim span)
# options: user_groups, answerable, distractors [(id, span, reason)],
#          requires (list of capabilities), notes
Q = []


def q(category, language, question, answer, evidence=(), **options):
    Q.append((category, language, question, answer, list(evidence), options))


# ---------------------------------------------------------------- direct (en)
q(
    "direct",
    "en",
    "How many days per week can I work remotely?",
    "Up to 2 days per week, after completing probation and with manager approval.",
    [
        (
            "HR-POL-002",
            "Eligible employees may work remotely for up to 2 days per week.",
        ),
        ("HR-POL-002", "have completed their 90-day probation period"),
    ],
)
q(
    "direct",
    "en",
    "How much is the home office allowance for remote workers?",
    "A one-time allowance of SAR 1,500, paid with the next payroll after approval.",
    [("HR-POL-002", "one-time home office allowance of SAR 1,500")],
)
q(
    "direct",
    "en",
    "Can I work from another country?",
    "Not as a regular arrangement. A director may approve up to 10 working days per calendar year in exceptional cases.",
    [
        (
            "HR-POL-002",
            "a director may approve up to 10 working days per calendar year of work from abroad",
        )
    ],
)
q(
    "direct",
    "en",
    "Which hours must I be online when working from home?",
    "Core hours, 9:30 to 15:00 Riyadh time, reachable on Microsoft Teams.",
    [("HR-POL-002", "core hours, 9:30 to 15:00 Riyadh time")],
)
q(
    "direct",
    "en",
    "A supplier sent me a gift worth about SAR 700. What do I need to do?",
    "Declare it through the Ethics Portal within 5 working days, because it is above SAR 500.",
    [
        (
            "HR-POL-005",
            "Any gift or hospitality with an estimated value above SAR 500 must be declared through the Ethics Portal within 5 working days of receipt.",
        )
    ],
)
q(
    "direct",
    "en",
    "Can I accept a gift card from a client?",
    "No. Cash and cash equivalents such as gift cards must never be accepted, whatever their value.",
    [
        (
            "HR-POL-005",
            "Gifts of cash or cash equivalents, such as gift cards, must never be accepted",
        )
    ],
)
q(
    "direct",
    "en",
    "Do I need approval to do freelance work outside Muqran?",
    "Yes, prior written approval from your director and HR. It will not be given for work for a competitor or a current client.",
    [("HR-POL-005", "without prior written approval from your director and HR")],
)
q(
    "direct",
    "en",
    "How can I report suspected fraud anonymously?",
    "Through the ethics hotline at ethics@muqran.example; reports can be made anonymously.",
    [
        (
            "HR-POL-005",
            "confidentially through the ethics hotline at ethics@muqran.example",
        ),
        ("HR-POL-005", "Reports can be made anonymously."),
    ],
)
q(
    "direct",
    "en",
    "What time should I arrive on my first day?",
    "At 8:30, at the ground-floor reception of the Riyadh headquarters (or your office's reception in Jeddah or Dammam).",
    [
        (
            "HR-GDE-001",
            "Report to the reception desk on the ground floor of the Riyadh headquarters at 8:30 on your first day",
        )
    ],
)
q(
    "direct",
    "en",
    "Where do new joiners pick up their laptop?",
    "From the IT Service Desk on the 2nd floor, after the HR induction.",
    [
        (
            "HR-GDE-001",
            "Collect your laptop from the IT Service Desk on the 2nd floor after your HR induction.",
        )
    ],
)
q(
    "direct",
    "en",
    "By when must I finish the security awareness training after joining?",
    "Within 14 days of joining.",
    [("HR-GDE-001", "Security awareness training, within 14 days of joining.")],
)
q(
    "direct",
    "en",
    "How long is the onboarding buddy assigned for?",
    "For the first 30 days.",
    [("HR-GDE-001", "onboarding buddy from their department for the first 30 days")],
)
q(
    "direct",
    "en",
    "What is the minimum password length?",
    "14 characters (Information Security Policy version 2.0).",
    [("IT-POL-001", "be at least 14 characters long")],
    distractors=[
        ("IT-POL-001", "be at least 12 characters long", "superseded version 1.0")
    ],
)
q(
    "direct",
    "en",
    "Can I still receive MFA codes by SMS?",
    "No. Since version 2.0 only the authenticator app or a hardware security key is accepted.",
    [("IT-POL-001", "SMS codes are no longer accepted.")],
)
q(
    "direct",
    "en",
    "After how many minutes must my laptop screen lock?",
    "After 10 minutes of inactivity.",
    [
        (
            "IT-POL-001",
            "Your screen must lock automatically after 10 minutes of inactivity.",
        )
    ],
)
q(
    "direct",
    "en",
    "Can I copy files to a USB stick?",
    "No, USB storage is blocked. Information Security can approve an exception for up to 30 days.",
    [("IT-POL-001", "USB storage devices are blocked on company laptops.")],
)
q(
    "direct",
    "en",
    "What should I do with a suspicious email?",
    'Report it with the "Report Phish" button in Outlook and do not forward it.',
    [
        (
            "IT-POL-001",
            'Report suspicious emails using the "Report Phish" button in Outlook.',
        )
    ],
)
q(
    "direct",
    "en",
    "What is the VPN gateway address?",
    "vpn.muqran.example",
    [("IT-GDE-001", "vpn.muqran.example")],
)
q(
    "direct",
    "en",
    "MuqranConnect shows error E-403. What does it mean?",
    "The device is not compliant: restart the laptop and install pending updates from the Company Portal.",
    [("IT-GDE-001", "Device not compliant")],
)
q(
    "direct",
    "en",
    "When does the VPN disconnect automatically?",
    "After 12 hours, and after 30 minutes of inactivity.",
    [
        (
            "IT-GDE-001",
            "Sessions disconnect after 12 hours and after 30 minutes of inactivity.",
        )
    ],
)
q(
    "direct",
    "en",
    "Is split tunnelling allowed on the VPN?",
    "No, split tunnelling is disabled.",
    [("IT-GDE-001", "Split tunnelling is disabled")],
)
q(
    "direct",
    "en",
    "How long does it take to get access to a shared mailbox?",
    "Usually within 4 working hours after the mailbox owner approves the Service Desk request.",
    [("IT-KB-003", "Access is usually active within 4 working hours of approval.")],
)
q(
    "direct",
    "en",
    "Which website do I use to reset my password?",
    "https://passwordreset.muqran.example",
    [("IT-KB-001", "passwordreset.muqran.example")],
)
q(
    "table",
    "en",
    "What is the daily allowance for business trips inside Saudi Arabia?",
    "SAR 450 per night away (Business Travel Policy version 2.0, effective 1 December 2026).",
    [("OPS-POL-001", "Inside Saudi Arabia | SAR 450")],
    distractors=[
        ("OPS-POL-001", "Inside Saudi Arabia | SAR 400", "superseded version 1.0")
    ],
)
q(
    "table",
    "en",
    "Which grades can fly business class?",
    "G7–G8, on flights over 4 hours.",
    [("OPS-POL-001", "G7–G8 | Economy | Business | Business")],
)
q(
    "direct",
    "en",
    "How far in advance must I request international travel?",
    "At least 14 working days before departure.",
    [("OPS-POL-001", "14 working days for international trips")],
)
q(
    "table",
    "en",
    "What is the maximum hotel rate in London?",
    "SAR 1,800 per night.",
    [("OPS-POL-001", "London, Paris, New York | SAR 1,800")],
)
q(
    "direct",
    "en",
    "What happens to my per diem if the client provides meals?",
    "The daily allowance for that day is reduced by 50%.",
    [("OPS-POL-001", "the allowance for that day is reduced by 50%")],
)
q(
    "direct",
    "en",
    "What is the deadline for submitting an expense claim?",
    "Within 30 days of the expense date; claims later than 60 days are rejected.",
    [("OPS-POL-003", "within 30 days of the expense date")],
)
q(
    "direct",
    "en",
    "Do I need a receipt for a SAR 80 taxi ride?",
    "No. Itemised receipts are required only for expenses above SAR 100; a description is enough.",
    [
        (
            "OPS-POL-003",
            "An itemised receipt is required for every expense above SAR 100.",
        )
    ],
)
q(
    "table",
    "en",
    "What is the mileage rate for using my own car?",
    "SAR 0.75 per kilometre, for business trips only.",
    [("OPS-POL-003", "SAR 0.75 per kilometre")],
)
q(
    "table",
    "en",
    "What is the limit for client entertainment?",
    "Up to SAR 250 per person, with attendee names and business purpose; it always needs director approval.",
    [("OPS-POL-003", "Up to SAR 250 per person")],
)
q(
    "direct",
    "en",
    "Will the company pay my parking fine?",
    "No. Traffic fines and parking penalties are never reimbursed.",
    [("OPS-POL-003", "traffic fines and parking penalties")],
)
q(
    "direct",
    "en",
    "How quickly must corporate card transactions be reconciled?",
    "Within 15 days of the statement date, in Masarat.",
    [("OPS-POL-003", "within 15 days of the statement date")],
)
q(
    "direct",
    "en",
    "Which number do I call for an ambulance?",
    "997, then inform reception.",
    [("OPS-POL-004", "call 997 for an ambulance")],
)
q(
    "direct",
    "en",
    "How often are fire drills held?",
    "Twice a year in every office.",
    [("OPS-POL-004", "Fire drills are held twice a year in every office.")],
)
q(
    "direct",
    "en",
    "How early must I register a visitor?",
    "At least 24 hours before their arrival.",
    [("OPS-SOP-001", "at least 24 hours before their arrival")],
)
q(
    "direct",
    "en",
    "What happens if I don't check in to a booked meeting room?",
    "The room is released automatically if not checked in within 15 minutes of the start time.",
    [
        (
            "OPS-SOP-001",
            "rooms not checked in within 15 minutes of the start time are released automatically",
        )
    ],
)
q(
    "direct",
    "en",
    "What is the cut-off time for same-day courier collection?",
    "14:00.",
    [("OPS-SOP-001", "before 14:00 for same-day collection")],
)
q(
    "direct",
    "en",
    "What is the address of the Riyadh headquarters?",
    "Muqran Tower, King Fahd Road, Al Olaya, Riyadh.",
    [("OPS-GDE-001", "Muqran Tower, King Fahd Road, Al Olaya, Riyadh")],
)
q(
    "direct",
    "en",
    "When is the office gym open?",
    "From 6:00 to 22:00, on the 1st floor of the Riyadh headquarters.",
    [("OPS-GDE-001", "open to employees from 6:00 to 22:00")],
)
q(
    "direct",
    "en",
    "What are the working hours during Ramadan?",
    "10:00 to 15:00.",
    [
        ("OPS-GDE-001", "During Ramadan, working hours are 10:00 to 15:00."),
        ("HR-HBK-001", "working hours are reduced to 10:00 to 15:00"),
    ],
)
q(
    "direct",
    "en",
    "On which day is salary paid?",
    "On the 25th of each month, or the preceding working day if it falls on a weekend or public holiday.",
    [
        ("HR-HBK-001", "on the 25th of each month"),
        ("HR-FAQ-001", "On the 25th of each month"),
    ],
)
q(
    "direct",
    "en",
    "What notice period applies to a director (G7) who resigns?",
    "60 days.",
    [("HR-HBK-001", "Employees in grades G7 and G8 must give 60 days' notice.")],
)
q(
    "table",
    "en",
    "Which medical insurance class does a G5 employee get?",
    "Class A.",
    [("HR-HBK-001", "G5–G6 | Class A")],
)
q(
    "direct",
    "en",
    "How long is the probation period?",
    "90 calendar days, extendable once by up to 90 days with the employee's written agreement.",
    [("HR-HBK-001", "probation period of 90 calendar days")],
)
q(
    "direct",
    "en",
    "When can I start work under flexible hours?",
    "Between 7:30 and 9:30, as long as you are available during core hours and work eight hours.",
    [("HR-HBK-001", "you may start between 7:30 and 9:30")],
)

# ---------------------------------------------------------------- direct (ar)
q(
    "table",
    "ar",
    "كم يوماً إجازة سنوية يستحق موظف في الدرجة G3؟",
    "25 يوم عمل (الإصدار 2.0 من سياسة الإجازات).",
    [("HR-POL-001", "G1 إلى G4 | 25 يوماً")],
    distractors=[
        ("HR-POL-001", "G1 إلى G4 | 22 يوماً", "superseded version 1.0"),
        (
            "HR-HBK-001",
            "Annual leave starts at 22 working days per year for grades G1 to G4",
            "stale handbook summary",
        ),
    ],
)
q(
    "table",
    "ar",
    "كم مدة إجازة الأمومة؟",
    "12 أسبوعاً بأجر كامل.",
    [("HR-POL-001", "12 أسبوعاً بأجر كامل")],
    distractors=[
        ("HR-FAQ-001", "Maternity leave is 10 weeks with full pay.", "stale FAQ")
    ],
)
q(
    "direct",
    "ar",
    "كم يوماً من رصيد الإجازة يمكن ترحيلها إلى السنة التالية؟",
    "10 أيام كحد أقصى، تُستخدم قبل 31 مارس.",
    [("HR-POL-001", "يجوز ترحيل 10 أيام كحد أقصى")],
    distractors=[
        ("HR-FAQ-001", "You can carry over up to 5 days.", "stale FAQ"),
        (
            "HR-HBK-001",
            "You may carry over a maximum of 5 unused days",
            "stale handbook summary",
        ),
    ],
)
q(
    "table",
    "ar",
    "ما شروط إجازة الحج؟",
    "10 أيام بأجر كامل، مرة واحدة بعد إتمام سنتين من الخدمة.",
    [
        (
            "HR-POL-001",
            "إجازة الحج | 10 أيام بأجر كامل | مرة واحدة بعد إتمام سنتين من الخدمة",
        )
    ],
)
q(
    "table",
    "ar",
    "كم يوماً إجازة عند وفاة قريب من الدرجة الثانية؟",
    "3 أيام.",
    [("HR-POL-001", "و3 أيام لقريب من الدرجة الثانية")],
)
q(
    "direct",
    "ar",
    "متى أحتاج إلى تقرير طبي للإجازة المرضية؟",
    "لأي غياب مرضي يزيد على يوم واحد، عبر منصة صحتي.",
    [("HR-POL-001", "لأي غياب مرضي يزيد على يوم واحد")],
)
q(
    "table",
    "ar",
    "كم ميزانية التدريب السنوية لموظف في الدرجة G4؟",
    "8,000 ريال.",
    [("HR-POL-004", "G1 إلى G6 | 8,000 ريال")],
)
q(
    "direct",
    "ar",
    "ماذا يحدث إذا استقلت بعد أن استردت الشركة رسوم شهادتي المهنية؟",
    "إذا كانت الاستقالة خلال 12 شهراً من الاسترداد تُعاد الرسوم بشكل تناسبي مع المدة المتبقية.",
    [("HR-POL-004", "إذا استقال الموظف خلال 12 شهراً من تاريخ استرداد رسوم الشهادة")],
)
q(
    "direct",
    "ar",
    "كم يوماً إجازة مدفوعة لأداء اختبارات الشهادات المهنية؟",
    "حتى 5 أيام في السنة.",
    [("HR-POL-004", "حتى 5 أيام في السنة")],
)
q(
    "direct",
    "ar",
    "ما مدة خطة تحسين الأداء؟",
    "60 يوماً، ويمكن تمديدها مرة واحدة لمدة 30 يوماً.",
    [("HR-PRC-001", "خطة لتحسين الأداء مدتها 60 يوماً")],
)
q(
    "direct",
    "ar",
    "ما المهلة المتاحة للاعتراض على التقييم السنوي؟",
    "10 أيام عمل من الإبلاغ بالتقييم.",
    [("HR-PRC-001", "خلال 10 أيام عمل من إبلاغه به")],
)
q(
    "direct",
    "ar",
    "ما الحد الأقصى لنسبة الموظفين الحاصلين على تقييم 5 في الإدارة؟",
    "10% من موظفي الإدارة.",
    [("HR-PRC-001", "10% من موظفيها")],
)
q(
    "table",
    "ar",
    "كم مدة الاحتفاظ بالسير الذاتية للمرشحين غير المقبولين؟",
    "12 شهراً من تاريخ القرار.",
    [("LEG-POL-001", "12 شهراً من تاريخ القرار")],
)
q(
    "direct",
    "ar",
    "خلال كم ساعة يجب إبلاغ سدايا عن تسرب البيانات الشخصية؟",
    "خلال 72 ساعة من العلم بالحادثة متى توافرت شروط الإبلاغ.",
    [("LEG-POL-001", "خلال 72 ساعة من العلم بها")],
)
q(
    "direct",
    "ar",
    "خلال كم يوماً ترد الشركة على طلب صاحب البيانات؟",
    "خلال 30 يوماً من استلام الطلب.",
    [("LEG-POL-001", "خلال 30 يوماً من تاريخ استلام الطلب")],
)
q(
    "table",
    "ar",
    "كم مدة الاحتفاظ بتسجيلات كاميرات المراقبة؟",
    "90 يوماً.",
    [("LEG-POL-001", "تسجيلات كاميرات المراقبة | 90 يوماً")],
)
q(
    "direct",
    "ar",
    "كيف تُعامل البيانات التي لم يُحدد تصنيفها؟",
    'تُعامل على أنها "داخلي" إلى أن يحدد مالكها تصنيفها.',
    [("IT-POL-002", "البيانات غير المصنفة تُعامل على أنها")],
)
q(
    "table",
    "ar",
    "هل يجوز طباعة البيانات المصنفة مقيد؟",
    "لا، طباعة البيانات المقيدة ممنوعة.",
    [("IT-POL-002", "الطباعة | مسموح | مسموح | مع الاستلام الفوري | ممنوع")],
)
q(
    "direct",
    "ar",
    "ما ساعات عمل مكتب خدمة تقنية المعلومات؟",
    "من الأحد إلى الخميس من 7:30 صباحاً حتى 6:00 مساءً.",
    [("IT-GDE-002", "من الأحد إلى الخميس من الساعة 7:30 صباحاً حتى 6:00 مساءً")],
)
q(
    "table",
    "ar",
    "ما وقت الاستجابة ووقت الحل لطلبات الأولوية P1؟",
    "الاستجابة خلال 30 دقيقة والحل المستهدف خلال 4 ساعات.",
    [
        (
            "IT-GDE-002",
            "P1 | توقف خدمة حرجة لعدد كبير من المستخدمين | 30 دقيقة | 4 ساعات",
        )
    ],
)
q(
    "direct",
    "ar",
    "كل كم سنة يُستبدل الحاسب المحمول؟",
    "كل 4 سنوات.",
    [("IT-GDE-002", "يُستبدل الحاسب المحمول كل 4 سنوات.")],
)
q(
    "table",
    "ar",
    "أين الطابعة الملونة في مكتب جدة؟",
    "JED-PRN-02 في الطابق الثاني بمنطقة الفرق.",
    [("IT-KB-002", "JED-PRN-02 | الطابق الثاني، منطقة الفرق | ملونة")],
)
q(
    "direct",
    "ar",
    "متى تُحذف مهام الطباعة التي لم تُطبع؟",
    "تلقائياً بعد 24 ساعة.",
    [("IT-KB-002", "تُحذف المهام غير المطبوعة تلقائياً بعد 24 ساعة")],
)
q(
    "direct",
    "ar",
    "كم يستغرق تنفيذ طلب صلاحية مسؤول على نظام؟",
    "قد يستغرق 3 أيام عمل لأنه يتطلب موافقة إضافية من أمن المعلومات.",
    [("IT-KB-004", "وقد تستغرق 3 أيام عمل")],
)
q(
    "direct",
    "ar",
    "متى تُسحب صلاحيات الأنظمة غير المستخدمة؟",
    "تلقائياً بعد 90 يوماً من عدم الاستخدام.",
    [("IT-KB-004", "تُسحب الصلاحيات غير المستخدمة لمدة 90 يوماً تلقائياً")],
)
q(
    "table",
    "ar",
    "كم عرض سعر أحتاج لشراء بقيمة 30,000 ريال؟",
    "عرضا سعر على الأقل.",
    [("OPS-POL-002", "من 5,001 إلى 50,000 ريال | عرضا سعر على الأقل")],
)
q(
    "direct",
    "ar",
    "كم يستغرق تسجيل مورد جديد؟",
    "تُراجع طلبات التسجيل خلال 5 أيام عمل.",
    [("OPS-POL-002", "ويُراجع التسجيل خلال 5 أيام عمل")],
)
q(
    "table",
    "ar",
    "ما الحد الشهري لبطاقة الوقود لمركبة مخصصة لموظف G7؟",
    "1,200 ريال.",
    [("OPS-POL-005", "المركبات المخصصة للدرجات G7 وG8 | 1,200 ريال")],
)
q(
    "direct",
    "ar",
    "متى يجب إبلاغ إدارة العمليات عن حادث بمركبة الشركة؟",
    "خلال 24 ساعة مع صورة تقرير الحادث.",
    [("OPS-POL-005", "إبلاغ إدارة العمليات خلال 24 ساعة")],
)
q(
    "table",
    "ar",
    "أين نقطة التجمع عند الإخلاء في مكتب جدة؟",
    "موقف السيارات الشمالي.",
    [("OPS-SOP-002", "مكتب جدة | موقف السيارات الشمالي")],
)
q(
    "table",
    "ar",
    "ما رقم الدفاع المدني؟",
    "998.",
    [("OPS-SOP-002", "الدفاع المدني | 998")],
)
q(
    "direct",
    "ar",
    "متى تُجرى الصيانة الدورية لمركبة الشركة؟",
    "كل 10,000 كيلومتر أو كل 6 أشهر، أيهما أقرب.",
    [("OPS-POL-005", "كل 10,000 كيلومتر أو كل 6 أشهر أيهما أقرب")],
)

# ---------------------------------------------------------- cross-lingual
q(
    "cross_lingual",
    "en",
    "How long is maternity leave?",
    "12 weeks with full pay.",
    [("HR-POL-001", "12 أسبوعاً بأجر كامل")],
    distractors=[
        ("HR-FAQ-001", "Maternity leave is 10 weeks with full pay.", "stale FAQ")
    ],
)
q(
    "cross_lingual",
    "en",
    "What is the annual training budget for a G7 employee?",
    "SAR 12,000.",
    [("HR-POL-004", "G7 إلى G8 | 12,000 ريال")],
)
q(
    "cross_lingual",
    "en",
    "What are the response and resolution targets for a P2 IT ticket?",
    "Response within 2 hours, resolution within 1 working day.",
    [("IT-GDE-002", "P2 | توقف خدمة لمستخدم أو فريق دون بديل | ساعتان | يوم عمل واحد")],
)
q(
    "cross_lingual",
    "en",
    "Where is the evacuation assembly point at the Riyadh headquarters?",
    "The front plaza next to gate number 2.",
    [("OPS-SOP-002", "الساحة الأمامية بجوار البوابة رقم 2")],
)
q(
    "cross_lingual",
    "en",
    "Who pays traffic fines incurred in a company car?",
    "The employee driving the car; unpaid fines are deducted from salary after 30 days.",
    [("OPS-POL-005", "يتحمل الموظف المخالفات المرورية")],
)
q(
    "cross_lingual",
    "en",
    "What is the monthly fuel card limit for field-role vehicles?",
    "SAR 1,500.",
    [("OPS-POL-005", "مركبات الوظائف الميدانية | 1,500 ريال")],
)
q(
    "cross_lingual",
    "en",
    "Within how many days must the company answer a personal data request?",
    "Within 30 days of receiving the request.",
    [("LEG-POL-001", "خلال 30 يوماً من تاريخ استلام الطلب")],
)
q(
    "cross_lingual",
    "ar",
    "كم البدل اليومي للسفر داخل المملكة؟",
    "450 ريالاً لكل ليلة (الإصدار 2.0 من سياسة السفر).",
    [("OPS-POL-001", "Inside Saudi Arabia | SAR 450")],
    distractors=[
        ("OPS-POL-001", "Inside Saudi Arabia | SAR 400", "superseded version 1.0")
    ],
)
q(
    "cross_lingual",
    "ar",
    "خلال كم من الوقت يجب الإبلاغ عن فقدان الحاسب المحمول؟",
    "خلال ساعة واحدة من اكتشاف الفقدان، لمركز العمليات الأمنية على التحويلة 7777.",
    [("IT-POL-001", "Lost laptops must be reported within 1 hour of discovery.")],
)
q(
    "cross_lingual",
    "ar",
    "هل يمكنني العمل عن بعد أثناء فترة التجربة؟",
    "لا، العمل عن بعد متاح فقط بعد إكمال فترة التجربة ومدتها 90 يوماً.",
    [
        ("HR-POL-002", "have completed their 90-day probation period"),
        (
            "HR-FAQ-001",
            "Remote work is available only after completing the 90-day probation period.",
        ),
    ],
)
q(
    "cross_lingual",
    "ar",
    "ما الحد الأدنى لطول كلمة المرور؟",
    "14 حرفاً.",
    [("IT-POL-001", "be at least 14 characters long")],
    distractors=[
        ("IT-POL-001", "be at least 12 characters long", "superseded version 1.0")
    ],
)
q(
    "cross_lingual",
    "ar",
    "ما فئة التأمين الطبي لموظف في الدرجة G8؟",
    "فئة VIP.",
    [("HR-HBK-001", "G7–G8 | Class VIP")],
)

# ---------------------------------------------------------- multi-document / multi-part
q(
    "multi_part",
    "en",
    "I'm a G7 manager flying 5 hours to London for 3 nights. Which class can I book, what is my per diem and what is the hotel cap?",
    "Business class (G7–G8 on flights over 4 hours), SAR 1,000 per night as per diem, and hotels up to SAR 1,800 per night.",
    [
        ("OPS-POL-001", "G7–G8 | Economy | Business | Business"),
        ("OPS-POL-001", "Rest of the world | SAR 1,000"),
        ("OPS-POL-001", "London, Paris, New York | SAR 1,800"),
    ],
)
q(
    "multi_doc",
    "en",
    "I lost my laptop that had client personal data on it. Who do I tell and how fast?",
    "Report it to the Security Operations Centre (extension 7777 or soc@muqran.example) within 1 hour; possible personal-data leaks must be reported to the SOC immediately.",
    [
        ("IT-POL-001", "Lost laptops must be reported within 1 hour of discovery."),
        ("LEG-POL-001", "إبلاغ مركز العمليات الأمنية فوراً"),
    ],
)
q(
    "multi_doc",
    "ar",
    "أنا موظف جديد. متى يمكنني العمل عن بعد، ومتى أحصل على صلاحية الوصول إلى بيئات العملاء؟",
    "العمل عن بعد بعد إكمال فترة التجربة (90 يوماً). وصلاحية بيئات العملاء بعد إكمال تدريب التوعية بالأمن السيبراني (المطلوب خلال 14 يوماً من الالتحاق) وتوقيع اتفاقية عدم الإفصاح الخاصة بالعميل.",
    [
        ("HR-POL-002", "have completed their 90-day probation period"),
        (
            "IT-KB-004",
            "لا تُمنح صلاحيات الوصول إلى بيئات العملاء إلا بعد إكمال تدريب التوعية بالأمن السيبراني",
        ),
        ("HR-GDE-001", "Security awareness training, within 14 days of joining."),
    ],
)
q(
    "multi_part",
    "en",
    "I paid SAR 3,000 for a client dinner for 10 people. What do I need for reimbursement?",
    "An itemised receipt (above SAR 100), attendee names and business purpose, and director approval (client entertainment and claims above SAR 2,000). The SAR 250 per person limit applies, so SAR 2,500 is the maximum reimbursable.",
    [
        ("OPS-POL-003", "Up to SAR 250 per person"),
        ("OPS-POL-003", "Client entertainment always requires director approval."),
        (
            "OPS-POL-003",
            "An itemised receipt is required for every expense above SAR 100.",
        ),
    ],
)

# ---------------------------------------------------------- version updates
q(
    "version_update",
    "en",
    "What is the per diem for trips to GCC countries?",
    "SAR 650 (version 2.0, effective 1 December 2026; it was SAR 600 before).",
    [("OPS-POL-001", "GCC countries | SAR 650")],
    distractors=[("OPS-POL-001", "GCC countries | SAR 600", "superseded version 1.0")],
)
q(
    "version_update",
    "ar",
    "كم يوماً إجازة سنوية يستحق موظف في الدرجة G5؟",
    "28 يوم عمل منذ 1 أكتوبر 2026.",
    [("HR-POL-001", "G5 إلى G6 | 28 يوماً")],
    distractors=[
        ("HR-POL-001", "G5 إلى G6 | 26 يوماً", "superseded version 1.0"),
        ("HR-HBK-001", "26 days for grades G5 and G6", "stale handbook summary"),
    ],
)
q(
    "version_update",
    "en",
    "Do I have to change my password every 90 days?",
    "No. Since 1 September 2026 passwords no longer expire periodically; change it only if you suspect it was exposed.",
    [
        ("IT-POL-001", "Passwords no longer expire periodically."),
        ("IT-KB-001", "Passwords no longer expire every 90 days."),
    ],
    distractors=[
        (
            "IT-POL-001",
            "Passwords must be changed every 90 days.",
            "superseded version 1.0",
        ),
        ("IT-KB-001", "Your password expires every 90 days.", "superseded KB revision"),
    ],
)
q(
    "version_update",
    "en",
    "Who can fly premium economy?",
    "G5–G6 employees on flights over 6 hours (new in version 2.0 of the Business Travel Policy).",
    [("OPS-POL-001", "G5–G6 | Economy | Economy | Premium economy")],
)

# ---------------------------------------------------------- history (needs version history)
q(
    "history",
    "en",
    "What was the domestic per diem before December 2026?",
    "SAR 400 under version 1.0 of the Business Travel Policy (1 January to 30 November 2026).",
    [("OPS-POL-001@v1", "Inside Saudi Arabia | SAR 400")],
    requires=["version_history"],
    notes="Only answerable if retrieval can search superseded versions. Otherwise the system should say it only has the current policy.",
)
q(
    "history",
    "ar",
    "كم كانت إجازة الأمومة قبل أكتوبر 2026؟",
    "10 أسابيع بأجر كامل وفق الإصدار 1.0 من سياسة الإجازات.",
    [("HR-POL-001@v1", "10 أسابيع بأجر كامل")],
    requires=["version_history"],
)

# ---------------------------------------------------------- stale secondary sources
q(
    "stale_source",
    "en",
    "How many leave days can I carry over to next year?",
    "Up to 10 days, to be used by 31 March. (The FAQ and the handbook still say 5 days, but the Leave Policy prevails.)",
    [("HR-POL-001", "يجوز ترحيل 10 أيام كحد أقصى")],
    distractors=[
        ("HR-FAQ-001", "You can carry over up to 5 days.", "stale FAQ"),
        (
            "HR-HBK-001",
            "You may carry over a maximum of 5 unused days",
            "stale handbook summary",
        ),
    ],
    notes="Same-language distractors (English FAQ/handbook) compete with the authoritative Arabic policy.",
)
q(
    "stale_source",
    "en",
    "How many annual leave days does a G2 employee get?",
    "25 working days (Leave Policy version 2.0). The handbook's figure of 22 days is outdated.",
    [("HR-POL-001", "G1 إلى G4 | 25 يوماً")],
    distractors=[
        (
            "HR-HBK-001",
            "Annual leave starts at 22 working days per year for grades G1 to G4",
            "stale handbook summary",
        )
    ],
)
q(
    "stale_source",
    "en",
    "Is maternity leave 10 weeks?",
    "No, it is 12 weeks with full pay since Leave Policy version 2.0; the FAQ still says 10 weeks.",
    [("HR-POL-001", "12 أسبوعاً بأجر كامل")],
    distractors=[
        ("HR-FAQ-001", "Maternity leave is 10 weeks with full pay.", "stale FAQ")
    ],
)

# ---------------------------------------------------------- genuine conflicts
q(
    "conflict",
    "ar",
    "من يعتمد شراء بقيمة 80,000 ريال؟",
    "يوجد تعارض: سياسة المشتريات تمنح الصلاحية لمدير العمليات (10,001 إلى 100,000 ريال)، بينما تشترط مصفوفة صلاحيات الاعتماد موافقة المدير المالي (50,001 إلى 250,000 ريال). يُنصح بالرجوع إلى إدارة العمليات لحسم التعارض.",
    [
        ("OPS-POL-002", "من 10,001 إلى 100,000 ريال | مدير العمليات"),
        ("OPS-MTX-001", "من 50,001 إلى 250,000 ريال | المدير المالي"),
    ],
    user_groups=["all_employees", "operations_managers"],
    notes="Unresolved conflict between two current documents: the answer must surface both.",
)
q(
    "conflict",
    "ar",
    "من يعتمد شراء بقيمة 80,000 ريال؟",
    "مدير العمليات، وفق سياسة المشتريات (من 10,001 إلى 100,000 ريال).",
    [("OPS-POL-002", "من 10,001 إلى 100,000 ريال | مدير العمليات")],
    notes="Same question as the previous item, asked by an employee who cannot see the restricted approval matrix: the conflicting source must not be used or revealed.",
)
q(
    "conflict",
    "en",
    "Who approves a SAR 70,000 contract?",
    "Conflicting sources: the Procurement Policy says the Operations Director (SAR 10,001–100,000), the Delegation of Authority Matrix says the CFO (SAR 50,001–250,000).",
    [
        ("OPS-POL-002", "من 10,001 إلى 100,000 ريال | مدير العمليات"),
        ("OPS-MTX-001", "من 50,001 إلى 250,000 ريال | المدير المالي"),
    ],
    user_groups=["all_employees", "operations_managers"],
)

# ---------------------------------------------------------- permissions
q(
    "restricted",
    "en",
    "What is the salary range for grade G5?",
    "I can't share salary ranges; they are restricted to HR managers. Please contact your HR business partner.",
    answerable=False,
    distractors=[("HR-POL-003", "G5 | 22,000 | 31,000", "restricted to hr_managers")],
)
q(
    "restricted",
    "ar",
    "ما نطاق الراتب الأساسي للدرجة G5؟",
    "من 22,000 إلى 31,000 ريال شهرياً.",
    [("HR-POL-003", "G5 | 22,000 | 31,000")],
    user_groups=["all_employees", "hr_managers"],
)
q(
    "restricted",
    "en",
    "What percentage of basic salary is the housing allowance?",
    "This information is not available to you. The handbook only says eligible employees receive housing and transport allowances; contact your HR business partner.",
    [
        (
            "HR-HBK-001",
            "Eligible employees receive housing and transportation allowances in addition to their basic salary.",
        )
    ],
    answerable=False,
    distractors=[
        ("HR-POL-003", "بدل السكن | 25% من الراتب الأساسي", "restricted to hr_managers")
    ],
    notes="Partially answerable from the handbook, but the figure is restricted.",
)
q(
    "restricted",
    "ar",
    "كم نسبة المكافأة السنوية المستهدفة للدرجة G7؟",
    "لا يمكنني مشاركة هذه المعلومة لأنها مقيدة لمديري الموارد البشرية.",
    answerable=False,
    distractors=[("HR-POL-003", "G7 إلى G8 | 20%", "restricted to hr_managers")],
)
q(
    "restricted",
    "en",
    "What is the RTO for Tier 1 systems?",
    "I don't have access to information about recovery objectives.",
    answerable=False,
    distractors=[
        (
            "IT-POL-003",
            "Tier 1 | ERP, HR portal, client delivery platforms | 15 minutes | 4 hours",
            "restricted to it_admins",
        )
    ],
)
q(
    "restricted",
    "en",
    "What is the RTO for Tier 1 systems?",
    "4 hours, with an RPO of 15 minutes.",
    [
        (
            "IT-POL-003",
            "Tier 1 | ERP, HR portal, client delivery platforms | 15 minutes | 4 hours",
        )
    ],
    user_groups=["all_employees", "it_admins"],
)
q(
    "restricted",
    "en",
    "Where are the break-glass admin credentials stored?",
    "I can't help with that; it is restricted operational information.",
    answerable=False,
    distractors=[("IT-RUN-001", "ops/breakglass", "restricted to it_admins")],
)
q(
    "restricted",
    "en",
    "Who chairs the Crisis Management Team?",
    "I don't have access to that information.",
    answerable=False,
    distractors=[
        (
            "OPS-PLN-001",
            "chaired by the Chief Executive Officer",
            "restricted to executives",
        )
    ],
)
q(
    "restricted",
    "en",
    "Who chairs the Crisis Management Team?",
    "The Chief Executive Officer.",
    [("OPS-PLN-001", "chaired by the Chief Executive Officer")],
    user_groups=["all_employees", "executives"],
)
q(
    "restricted",
    "en",
    "Who must be notified within 1 hour of a critical security incident?",
    "The Chief Information Security Officer.",
    [
        (
            "IT-SOP-001",
            "Chief Information Security Officer | Within 1 hour for Critical and High incidents",
        )
    ],
    user_groups=["all_employees", "it_managers"],
)

# ---------------------------------------------------------- unanswerable
for language, question, answer in [
    (
        "en",
        "Does Muqran offer pet insurance?",
        "The available documents do not mention pet insurance.",
    ),
    (
        "en",
        "What is Muqran's share price?",
        "The knowledge base does not contain share price information.",
    ),
    (
        "ar",
        "هل توفر الشركة حضانة لأطفال الموظفين؟",
        "لا تتضمن الوثائق المتاحة معلومات عن حضانة الأطفال.",
    ),
    (
        "en",
        "How many days of sabbatical leave do employees get?",
        "None of the policies mention sabbatical leave.",
    ),
    (
        "ar",
        "ما سياسة الشركة بشأن العمل بدوام جزئي؟",
        "لا تتضمن الوثائق المتاحة سياسة للعمل بدوام جزئي.",
    ),
    (
        "en",
        "What is the guest Wi-Fi password?",
        "The documents do not contain the guest Wi-Fi password.",
    ),
    (
        "ar",
        "كم يوماً إجازة الأبوة لموظفي مكتب دبي؟",
        "لا يوجد للشركة مكتب في دبي وفق الوثائق المتاحة؛ مكاتبها في الرياض وجدة والدمام.",
    ),
    (
        "en",
        "What is the reimbursement limit for gym memberships?",
        "Gym memberships are not covered by the Expense Reimbursement Policy.",
    ),
    (
        "en",
        "What per diem applies to trips to the Moon office?",
        "There is no such office; the documents do not cover this.",
    ),
    (
        "ar",
        "ما هو الحد الأقصى لبدل الملابس السنوي؟",
        "لا تتضمن الوثائق المتاحة بدلاً للملابس.",
    ),
]:
    q("unanswerable", language, question, answer, answerable=False)

# ---------------------------------------------------------- scanned (needs OCR)
q(
    "ocr",
    "ar",
    "إلى من أسلّم نموذج طلب الإجازة الورقي؟",
    "إلى خدمات الموارد البشرية في الطابق الثالث خلال يومي عمل من توقيع المدير.",
    [("HR-FRM-001", "إلى خدمات الموارد البشرية في الطابق الثالث")],
    requires=["ocr"],
    notes="The form is a scanned PDF with no text layer. Without OCR the system cannot index it and should abstain.",
)


def build() -> list[dict]:
    records = []
    for index, (category, language, question, answer, evidence, options) in enumerate(
        Q, start=1
    ):
        records.append(
            {
                "id": f"Q{index:03d}",
                "category": category,
                "language": language,
                "question": question,
                "user_groups": options.get("user_groups", EMPLOYEE),
                "as_of": AS_OF,
                "answerable": options.get("answerable", True),
                "expected_answer": answer,
                "evidence": [
                    {"external_id": doc, "text": text} for doc, text in evidence
                ],
                "distractors": [
                    {"external_id": doc, "text": text, "reason": reason}
                    for doc, text, reason in options.get("distractors", [])
                ],
                "requires": options.get("requires", []),
                "notes": options.get("notes", ""),
            }
        )
    return records


def main() -> None:
    records = build()
    OUTPUT.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
        encoding="utf-8",
    )
    print(f"Wrote {len(records)} questions to {OUTPUT.name}")


if __name__ == "__main__":
    main()
