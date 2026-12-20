"""게임 데이터: 직업, 카드, 보드. 금액 단위는 모두 '만원'."""

# ── 직업 ────────────────────────────────────────────────
# pay: 월 상환액, debt: 남은 원금
# 참고 카드 금액은 게임용 고정 환율(1달러 = 1,400원)로 환산했다.
JOBS = [
    {"id": "nurse", "name": "간호사", "salary": 434, "tax": 84, "living": 84, "child": 28, "savings": 70,
     "loans": {"house": (56, 6580), "student": (14, 840), "car": (14, 700), "card": (28, 560)}},
    {"id": "teacher", "name": "초등교사", "salary": 462, "tax": 70, "living": 98, "child": 28, "savings": 56,
     "loans": {"house": (70, 7000), "student": (14, 1680), "car": (14, 700), "card": (28, 560)}},
    {"id": "doctor", "name": "의사", "salary": 1848, "tax": 448, "living": 280, "child": 98, "savings": 490,
     "loans": {"house": (266, 28280), "student": (98, 21000), "car": (42, 2660), "card": (28, 1400)}},
    {"id": "pilot", "name": "항공기 조종사", "salary": 1330, "tax": 280, "living": 280, "child": 56, "savings": 350,
     "loans": {"house": (140, 12600), "student": (0, 0), "car": (42, 2100), "card": (98, 3080)}},
    {"id": "lawyer", "name": "변호사", "salary": 1050, "tax": 252, "living": 210, "child": 56, "savings": 280,
     "loans": {"house": (154, 16100), "student": (42, 10920), "car": (28, 1540), "card": (28, 980)}},
    {"id": "mechanic", "name": "정비공", "salary": 280, "tax": 56, "living": 56, "child": 14, "savings": 98,
     "loans": {"house": (42, 4340), "student": (0, 0), "car": (14, 420), "card": (14, 420)}},
    {"id": "business_manager", "name": "비즈니스 매니저", "salary": 644, "tax": 126, "living": 140, "child": 42, "savings": 56,
     "loans": {"house": (98, 10500), "student": (14, 1680), "car": (14, 840), "card": (28, 560)}},
    {"id": "secretary", "name": "비서", "salary": 350, "tax": 70, "living": 84, "child": 14, "savings": 98,
     "loans": {"house": (56, 5320), "student": (0, 0), "car": (14, 560), "card": (14, 420)}},
    {"id": "engineer", "name": "공학자", "salary": 686, "tax": 140, "living": 140, "child": 28, "savings": 56,
     "loans": {"house": (98, 10500), "student": (14, 1680), "car": (28, 980), "card": (28, 700)}},
    {"id": "janitor", "name": "관리인", "salary": 224, "tax": 42, "living": 42, "child": 14, "savings": 84,
     "loans": {"house": (28, 2800), "student": (0, 0), "car": (14, 560), "card": (14, 420)}},
    {"id": "truck_driver", "name": "트럭운전사", "salary": 350, "tax": 70, "living": 84, "child": 28, "savings": 112,
     "loans": {"house": (56, 5320), "student": (0, 0), "car": (14, 560), "card": (14, 420)}},
    {"id": "police_officer", "name": "경찰관", "salary": 420, "tax": 84, "living": 98, "child": 28, "savings": 70,
     "loans": {"house": (56, 6440), "student": (0, 0), "car": (14, 700), "card": (14, 420)}},
]

LOAN_NAMES = {"house": "주택담보대출", "student": "학자금대출", "car": "자동차 할부", "card": "카드 할부"}

BANK_UNIT = 140        # $1,000에 해당하는 대출 단위
BANK_RATE = 14         # 대출 140만원당 월 이자 14만원 (월 10%)
MAX_CHILDREN = 3
CHARITY_TURNS = 3
JOBLOSS_SKIP = 2

# ── 꿈 ─────────────────────────────────────────────────
def _from_dollars(amount: int) -> int | float:
    """참고 보드의 달러 금액을 게임용 환율로 만원 단위로 환산한다."""
    whole, remainder = divmod(amount * 1400, 10000)
    return whole if not remainder else amount * 1400 / 10000


DREAMS = [
    {"id": "hawaii", "name": "하와이 섬 여행", "cost": _from_dollars(100_000),
     "description": "하와이에서 두 달을 보내며 피로를 풀고, 해변에서 낭만적인 밤과 쇼핑을 즐깁니다."},
    {"id": "spa_trip", "name": "동남아 스파·요가 여행", "cost": _from_dollars(150_000),
     "description": "동남아 5개 나라를 돌며 스파와 요가로 휴식합니다. 머무는 기간과 돌아올 때는 스스로 정합니다."},
    {"id": "mini_farm", "name": "도심 미니 농장", "cost": _from_dollars(150_000),
     "description": "도시에 작은 농장을 만들어 아이들이 동물과 식물을 직접 접하고 배울 기회를 마련합니다."},
    {"id": "yacht_racing", "name": "요트 경주", "cost": _from_dollars(150_000),
     "description": "친구와 이탈리아 포르토체르보를 찾아 현지 요트 경주에 출전합니다."},
    {"id": "heliboard", "name": "뉴질랜드 헬기 스노보드", "cost": _from_dollars(200_000),
     "description": "낮에는 헬기로 해리스 산맥에 올라 스노보드를 타고, 밤에는 개인 별장에서 가족과 파티를 즐깁니다."},
    {"id": "premier_league", "name": "프리미어리그 시즌권", "cost": _from_dollars(200_000),
     "description": "음식과 음료 서비스가 포함된 20인용 로열석으로 영국 프리미어리그 한 시즌을 관람할 수 있는 티켓을 삽니다."},
    {"id": "mediterranean", "name": "지중해 전용 크루즈", "cost": _from_dollars(200_000),
     "description": "친구 12명과 한 달간 지중해를 항해하며 프랑스, 이탈리아, 그리스의 작은 항구에 들릅니다."},
    {"id": "peace_corps", "name": "자본가 평화봉사단", "cost": _from_dollars(200_000),
     "description": "개발도상국에 무역학교를 세우고, 현업 사업가들이 실무 경험을 학생들에게 전합니다."},
    {"id": "ocean", "name": "바다 살리기", "cost": _from_dollars(250_000),
     "description": "오염된 바다를 되살리는 데 기부하고, 태평양 쓰레기섬 정화 같은 해양 환경 활동에 참여합니다."},
    {"id": "epidemic_research", "name": "코로나19·감염병 연구센터", "cost": _from_dollars(250_000),
     "description": "코로나19 치료제 개발과 앞으로의 감염병 예방을 위해 연구자와 의료진을 지원합니다."},
    {"id": "world_golf", "name": "세계 골프 여행", "cost": _from_dollars(300_000),
     "description": "친구 세 명과 일등석으로 두바이에 가서 5성급 호텔에 머물며, 두바이 크릭 클럽에서 라운드를 즐깁니다."},
    {"id": "youth_space", "name": "청년 문화 공간", "cost": _from_dollars(300_000),
     "description": "청년들이 각자의 취미를 자유롭게 즐길 수 있도록 문화 공간을 엽니다."},
    {"id": "forest", "name": "숲 구입", "cost": _from_dollars(300_000),
     "description": "자연림을 보호하기 위해 24만 평의 땅을 기부합니다. 숲을 가꾸고 누구나 산림욕과 산책을 즐길 수 있도록 길을 냅니다."},
    {"id": "art_contest", "name": "예술 경연대회 후원", "cost": _from_dollars(300_000),
     "description": "예술가들이 참가하는 경연대회 아트 프라이즈를 후원합니다."},
    {"id": "space_dinner", "name": "일론 머스크와 저녁 식사", "cost": _from_dollars(300_000),
     "description": "일론 머스크와 저녁을 먹으며 솔라시티의 사업과 투자에 대해 이야기합니다."},
    {"id": "power_of_five", "name": "5의 힘 캠페인", "cost": _from_dollars(300_000),
     "description": "아동 영양실조를 해결하는 데 기부하고, 뉴트리라이트와 함께 캠페인을 진행합니다."},
    {"id": "camper_tour", "name": "캠핑카로 세계 일주", "cost": _from_dollars(300_000),
     "description": "캠핑카로 6개월간 여행하며, 들르는 도시에서 친구를 사귀고 지역 축제에도 참여합니다."},
    {"id": "kids_business", "name": "어린이 경영 학교", "cost": _from_dollars(300_000),
     "description": "어린 예비 창업가들이 사업과 투자의 기초를 배우고, 실제로 창업할 때 도움을 받을 수 있는 학교를 세웁니다."},
    {"id": "garden_house", "name": "정원이 있는 집", "cost": _from_dollars(500_000),
     "description": "도심 가까이에 400평 규모의 정원이 딸린 집을 사서 정원을 가꾸고 친구들을 자주 초대합니다."},
    {"id": "sports_car", "name": "페라리 구입", "cost": _from_dollars(650_000),
     "description": "성공을 기념해 드림카였던 페라리를 구입합니다."},
    {"id": "private_jet", "name": "전용 비행기 구입", "cost": _from_dollars(80_000_000),
     "description": "에어버스 ACJ319를 전용기로 구입해 원하는 곳으로 언제든 떠날 수 있게 합니다."},
    {"id": "basketball_team", "name": "NBA 농구팀 인수", "cost": _from_dollars(275_000_000),
     "description": "지역사회에 기여하기 위해 NBA 구단을 사들입니다."},
    {"id": "children_hospital", "name": "어린이병원", "cost": _from_dollars(500_000),
     "description": "지역 어린이에게 전문 진료를 제공할 병원을 열고, 질 좋은 의료 서비스를 이어가도록 꾸준히 기부합니다."},
]
DREAMS_BY_ID = {dream["id"]: dream for dream in DREAMS}

# ── 주식 종목 ───────────────────────────────────────────
STOCKS = {
    "HB": "한빛전자",
    "PR": "푸른제약",
    "SB": "새벽식품",
    "GB": "금빛은행",
    "TSLA": "테슬라",
}

# ── 작은 기회 ───────────────────────────────────────────
# type: stock | asset | split | capitalReduction | delist
# asset kind: 시장 카드에서 매수 제안과 짝을 맞추는 키
def _stock(sym, price, n):
    company_news = {
        "HB": ("전자제품 주문이 지연되어 실적 전망이 낮아졌어요.", "신제품 출하량이 늘면서 매수 문의가 늘었어요."),
        "PR": ("신약 심사 일정이 늦어지면서 주가가 내려갔어요.", "새 유통 계약이 공개되면서 거래가 활발해졌어요."),
        "SB": ("원재료 가격이 오르면서 이익률이 낮아졌어요.", "신규 납품처를 확보하면서 실적 기대가 높아졌어요."),
        "GB": ("대출 연체가 늘면서 투자자들이 보수적으로 움직여요.", "수수료 수입이 늘면서 실적 전망이 좋아졌어요."),
    }
    lower, higher = company_news[sym]
    news = lower if price < 3 else higher
    return [{"type": "stock", "symbol": sym, "price": price, "text": news} for _ in range(n)]


def _reference_property(kind, name, price, deposit, cashflow, text):
    return {
        "type": "asset", "kind": kind, "name": name, "cost": _from_dollars(price),
        "down": _from_dollars(deposit), "cf": _from_dollars(cashflow), "text": text,
    }


_TESLA_REFERENCE_RANGE = [_from_dollars(5), _from_dollars(30)]


SMALL_DEALS = (
    _stock("HB", 1, 2) + _stock("HB", 2, 2) + _stock("HB", 3, 1) + _stock("HB", 4, 1) + _stock("HB", 5, 1)
    + _stock("PR", 1, 2) + _stock("PR", 2, 1) + _stock("PR", 3, 2) + _stock("PR", 5, 1)
    + _stock("SB", 1, 1) + _stock("SB", 2, 2) + _stock("SB", 4, 2)
    + _stock("GB", 2, 2) + _stock("GB", 3, 2) + _stock("GB", 4, 1)
    + [
        {"type": "stock", "symbol": "TSLA", "price": _from_dollars(5), "referenceRange": _TESLA_REFERENCE_RANGE,
         "text": "물가와 금리가 함께 오르면서 전기차 구입을 미루는 고객이 늘었어요. 주가도 낮아졌어요."},
        {"type": "stock", "symbol": "TSLA", "price": _from_dollars(40), "referenceRange": _TESLA_REFERENCE_RANGE,
         "text": "전기차 종목에 자금이 몰리면서 통상적인 거래 범위보다 높은 가격에 거래돼요."},
        {"type": "stock", "symbol": "TSLA", "price": _from_dollars(80), "referenceRange": _TESLA_REFERENCE_RANGE,
         "sellOnly": True, "text": "전기차 판매가 크게 늘자 보유 주식을 높은 가격에 정리할 기회가 생겼어요."},
        {"type": "capitalReduction", "symbol": "TSLA", "text": "실적 부진이 이어져 회사가 자본을 줄이기로 했어요."},
        {"type": "split", "symbol": "TSLA", "name": "무상증자", "text": "사업이 안정되자 회사가 기존 주주에게 주식을 추가로 배정했어요."},
        {"type": "split", "symbol": "HB", "text": "한빛전자 주식 2:1 분할! 보유자 전원 주식 수가 2배가 됩니다."},
        {"type": "split", "symbol": "SB", "text": "새벽식품 주식 2:1 분할! 보유자 전원 주식 수가 2배가 됩니다."},
        {"type": "delist", "symbol": "PR", "text": "푸른제약 임상 실패로 상장 폐지! 보유자 전원 주식이 사라집니다."},
    ]
    + [{"type": "asset", "kind": "oneroom", "name": "원룸 오피스텔", "cost": 9000, "down": 900, "cf": 40,
        "text": "역 근처 원룸에 세입자가 거주 중이에요. 매입 직후 기존 임대차 계약에 따라 월세를 받아요."} for _ in range(3)]
    + [{"type": "asset", "kind": "villa", "name": "투룸 빌라", "cost": 12000, "down": 1200, "cf": 50,
        "text": "오래된 건물이지만 공용부 관리 상태가 좋아요. 학교와 마트가 가까워 두 사람이 살 집을 찾는 수요가 있어요."} for _ in range(2)]
    + [
        _reference_property("condo_2_1", "은행 매각 콘도 (방 2·욕실 1)", 40_000, 5_000, 220,
                            "은행이 담보로 잡았던 콘도를 매물로 내놨어요. 매입 조건을 확인하고 임대로 운영할 수 있어요."),
        _reference_property("house_3_2", "이주 예정 급매 주택 (방 3·욕실 2)", 50_000, 4_000, 130,
                            "해외로 이주하는 집주인이 출국 전에 거래를 마치려고 가격을 낮췄어요."),
        _reference_property("house_3_2", "장기 공실 할인 주택 (방 3·욕실 2)", 45_000, 2_000, 250,
                            "직원 이사 과정에서 회사가 매입한 집이에요. 빈집으로 오래 남아 매입 가격이 내려갔어요."),
        _reference_property("house_3_2", "재경매 주택 (방 3·욕실 2)", 50_000, 0, -100,
                            "구도심 주택이 유찰 뒤 다시 나왔어요. 계약금 없이 살 수 있고, 보유하는 동안 매달 비용이 발생해요."),
        {"type": "asset", "kind": "villa", "name": "급매 투룸 빌라", "cost": 10000, "down": 800, "cf": 60,
         "text": "이사를 앞둔 집주인이 잔금일을 앞당기려고 가격을 낮췄어요. 낮은 계약금으로 월 임대 수입을 얻을 수 있어요."},
        {"type": "asset", "kind": "villa", "name": "외곽 투룸 빌라", "cost": 11000, "down": 1100, "cf": -5,
         "text": "역에서 멀어 새 세입자를 찾는 데 시간이 걸려요. 현재 임대 수입으로는 매달 나가는 비용을 다 충당하기 어려워요."},
        {"type": "asset", "kind": "land", "name": "개발 예정지 토지", "cost": 2000, "down": 2000, "cf": 0,
         "text": "교통 계획이 논의되는 지역의 빈 땅이에요. 보유 중 월수입은 0원이고, 수익은 시장에서 받을 매각 제안에 달려 있어요."},
        {"type": "asset", "kind": "land", "name": "농지 한 필지", "cost": 1500, "down": 1500, "cf": 0,
         "text": "경작지로 쓰였던 땅이에요. 현재 임대 계약이 없어 월수입은 0원이에요."},
        {"type": "asset", "kind": "vending", "name": "자판기 사업", "cost": 500, "down": 500, "cf": 30,
         "text": "학교 앞 자판기 세 대를 묶어서 인수해요. 학기 중 유동 인구가 많고, 상품 보충과 장비 점검이 필요해요."},
        {"type": "asset", "kind": "vending", "name": "인형뽑기 기계", "cost": 400, "down": 400, "cf": 20,
         "text": "상가 입구의 인형뽑기 두 대가 매물로 나왔어요. 손님이 몰리는 주말에 매출이 집중돼요."},
        {"type": "asset", "kind": "gold", "name": "금 10돈", "cost": 300, "down": 300, "cf": 0,
         "text": "귀금속점에서 실물 금을 판매해요. 매월 수입은 0원이고, 차익은 구입가와 매각가의 차이로 결정돼요."},
        {"type": "asset", "kind": "gold", "name": "금 10돈", "cost": 250, "down": 250, "cf": 0,
         "text": "귀금속상이 재고를 줄이면서 금을 할인 판매해요. 매달 들어오는 돈은 0원이라 매각 기회가 중요해요."},
    ]
)

# ── 큰 기회 ─────────────────────────────────────────────
BIG_DEALS = [
    {"type": "asset", "kind": "multi", "name": "4세대 다가구주택", "cost": 60000, "down": 3000, "cf": 300,
     "text": "주택가의 4세대가 모두 임대 중이라 매입 직후 월세를 받을 수 있어요. 보일러와 공용 시설 관리는 건물주가 맡아요."},
    {"type": "asset", "kind": "multi", "name": "6세대 다가구주택", "cost": 85000, "down": 4000, "cf": 440,
     "text": "대학가 도보권이라 학생 임차 수요가 꾸준해요. 학기 교체기에 계약이 한꺼번에 끝날 수 있어요."},
    {"type": "asset", "kind": "multi", "name": "8세대 원룸 건물", "cost": 100000, "down": 5000, "cf": 560,
     "text": "직장인 수요가 많은 지역의 8세대 원룸 건물이에요. 여러 세대에서 월세를 받는 만큼 공용부 관리 부담도 커요."},
    {"type": "asset", "kind": "multi", "name": "노후 다가구주택", "cost": 50000, "down": 2500, "cf": 120,
     "text": "오래된 주택을 낮은 계약금에 살 수 있어요. 설비를 자주 손봐야 해서 월세에서 실제로 남는 돈은 적어요."},
    {"type": "asset", "kind": "shop", "name": "1층 상가", "cost": 80000, "down": 4000, "cf": 500,
     "text": "대로변 1층을 편의점이 장기 임차 중이에요. 인수하면 바로 임대료를 받지만 수입이 한 임차인에게 집중돼요."},
    {"type": "asset", "kind": "shop", "name": "신축 상가 분양", "cost": 70000, "down": 2500, "cf": -30,
     "text": "입주가 시작된 단지 앞 신축 상가예요. 현재 공실이라 임대료 수입 없이 매달 대출 이자가 나가요."},
    {"type": "asset", "kind": "cafe", "name": "동네 카페 인수", "cost": 5000, "down": 2500, "cf": 240,
     "text": "주택가 단골 손님이 많은 카페예요. 기존 직원이 운영을 맡고, 평일 매출은 주변 주민의 방문에 달려 있어요."},
    {"type": "asset", "kind": "cafe", "name": "프랜차이즈 분식점", "cost": 7000, "down": 2000, "cf": 220,
     "text": "학원가의 분식점을 인수해요. 본사가 식자재 공급과 운영 교육을 지원하고, 매출은 방학의 영향을 받아요."},
    {"type": "asset", "kind": "carwash", "name": "셀프 세차장", "cost": 8000, "down": 1500, "cf": 300,
     "text": "차량 통행이 많은 길목의 무인 세차장이에요. 주말에 손님이 몰리고, 장비를 정기적으로 점검해야 해요."},
    {"type": "asset", "kind": "parking", "name": "도심 주차장 부지", "cost": 30000, "down": 2000, "cf": 160,
     "text": "업무지구 방문객에게 주차 공간을 빌려주고 있어요. 현재 수입은 주차료에서 나오고, 개발 여부는 지구 계획에 달려 있어요."},
    {"type": "asset", "kind": "laundry", "name": "코인 빨래방", "cost": 6000, "down": 1200, "cf": 200,
     "text": "1인 가구가 많은 원룸촌의 무인 빨래방이에요. 세탁 수요가 꾸준하고 전기료와 장비 관리비가 매달 들어요."},
    {"type": "asset", "kind": "multi", "name": "경매 다가구주택", "cost": 40000, "down": 2000, "cf": 260,
     "text": "임대 중인 다가구주택이 경매에 나왔어요. 다른 다가구 매물보다 매입 부담이 낮고, 인수 뒤 설비 상태를 점검해야 해요."},
]

REAL_ESTATE_KINDS = ("oneroom", "villa", "land", "multi", "shop", "parking", "condo_2_1", "house_3_2")

KIND_NAMES = {
    "oneroom": "원룸 오피스텔", "villa": "투룸 빌라", "land": "토지", "vending": "자판기·기계",
    "gold": "금", "multi": "다가구주택", "shop": "상가", "cafe": "카페·음식점", "carwash": "세차장",
    "parking": "주차장", "laundry": "빨래방",
    "condo_2_1": "콘도 (방 2·욕실 1)", "house_3_2": "주택 (방 3·욕실 2)",
}

# ── 시장 카드 ───────────────────────────────────────────
# offer: 해당 kind 자산을 price에 팔 수 있음 (대출 원금은 갚고 남는 돈을 받음)
# boost: 해당 kind 자산 현금흐름 +amount (영구)
# repair: 해당 kind를 가진 '현재 플레이어'만 1채당 amount 지출
# none: 아무 일 없음
MARKET_CARDS = [
    {"type": "offer", "kind": "condo_2_1", "price": _from_dollars(45_000), "text": "임대용 소형 콘도를 찾던 매수자가 제안가를 냈어요."},
    {"type": "offer", "kind": "condo_2_1", "price": _from_dollars(65_000), "text": "소형 콘도의 거래가 활발해지면서 투자자가 높은 금액을 제시했어요."},
    {"type": "offer", "kind": "house_3_2", "price": _from_dollars(65_000), "text": "방 세 개가 필요한 가구가 집을 구하고 있어요."},
    {"type": "offer", "kind": "house_3_2", "price": _from_dollars(135_000), "text": "가족용 주택의 매물이 줄자 높은 가격에 사겠다는 제안이 들어왔어요."},
    {"type": "offer", "kind": "oneroom", "price": 13000, "text": "신혼부부가 원룸 오피스텔을 찾고 있어요."},
    {"type": "offer", "kind": "oneroom", "price": 11000, "text": "투자자가 원룸 오피스텔을 사고 싶어 해요."},
    {"type": "offer", "kind": "villa", "price": 17000, "text": "재개발 소식! 투룸 빌라 매수 문의가 몰립니다."},
    {"type": "offer", "kind": "villa", "price": 14000, "text": "투룸 빌라를 사려는 사람이 나타났어요."},
    {"type": "offer", "kind": "land", "price": 8000, "text": "토지에 신도시 개발이 확정됐어요!"},
    {"type": "offer", "kind": "land", "price": 4000, "text": "공장 부지를 찾는 회사가 토지를 사겠대요."},
    {"type": "offer", "kind": "gold", "price": 600, "text": "안전자산 수요가 몰리자 귀금속 업체가 금을 사들이고 있어요."},
    {"type": "offer", "kind": "gold", "price": 450, "text": "금값이 오르자 귀금속 상인이 보유 중인 금을 매입하겠다고 제안했어요."},
    {"type": "offer", "kind": "multi", "price": 110000, "text": "부동산 회사가 다가구주택을 통째로 사겠대요."},
    {"type": "offer", "kind": "multi", "price": 90000, "text": "다가구주택 매수 희망자가 나타났어요."},
    {"type": "offer", "kind": "shop", "price": 120000, "text": "대기업이 1층 상가를 사려고 해요."},
    {"type": "offer", "kind": "cafe", "price": 15000, "text": "카페·음식점을 인수하겠다는 사람이 나타났어요."},
    {"type": "offer", "kind": "carwash", "price": 20000, "text": "세차장 체인이 세차장 인수를 제안했어요."},
    {"type": "offer", "kind": "parking", "price": 60000, "text": "주차장 부지에 오피스텔 개발 계획! 높은 값에 팔 수 있어요."},
    {"type": "offer", "kind": "laundry", "price": 12000, "text": "빨래방을 사겠다는 사람이 나타났어요."},
    {"type": "offer", "kind": "vending", "price": 1200, "text": "자판기·기계를 사겠다는 업체가 있어요."},
    {"type": "boost", "kind": "vending", "amount": 10, "text": "주변 유동 인구가 늘면서 자판기와 오락 기계 매출이 꾸준히 늘었어요."},
    {"type": "boost", "kind": "cafe", "amount": 20, "text": "동네가 맛집 거리로 알려지면서 꾸준히 찾는 손님이 늘었어요."},
    {"type": "repair", "kind": "multi", "amount": 500, "text": "난방 점검에서 보일러 결함이 발견됐어요. 해당 건물은 수리를 진행합니다."},
    {"type": "repair", "kind": "villa", "amount": 200, "text": "장마 뒤 빌라에 누수가 확인돼 수리 업체를 불렀어요."},
    {"type": "none", "text": "부동산 시장이 조용합니다. 아무 일도 일어나지 않았어요."},
]


def _price_ranges(cards: list[dict], card_type: str, key: str) -> dict[str, tuple[int, int]]:
    """같은 종목이나 자산 분류에 실제로 나오는 거래 가격의 최저·최고값."""
    ranges = {}
    for card in cards:
        if card["type"] == card_type:
            group, price = card[key], card["price"]
            low, high = ranges.get(group, (price, price))
            ranges[group] = (min(low, price), max(high, price))
    return ranges


STOCK_PRICE_RANGES = _price_ranges(SMALL_DEALS, "stock", "symbol")
MARKET_OFFER_RANGES = _price_ranges(MARKET_CARDS, "offer", "kind")

# ── 소비 카드 ───────────────────────────────────────────
SPENDING_CARDS = [
    {"name": "새 스마트폰", "cost": 150},
    {"name": "가족 여행", "cost": 300},
    {"name": "명품 가방", "cost": 400},
    {"name": "동창회 회비", "cost": 50},
    {"name": "최신 게임기", "cost": 60},
    {"name": "헬스장 1년 회원권", "cost": 80},
    {"name": "고급 커피 머신", "cost": 120},
    {"name": "자동차 수리", "cost": 200},
    {"name": "친구들과 고급 외식", "cost": 30},
    {"name": "대형 TV 교체", "cost": 250},
    {"name": "충동구매한 운동기구", "cost": 70},
    {"name": "결혼식 축의금", "cost": 20},
    {"name": "온라인 쇼핑 몰아 사기", "cost": 90},
    {"name": "아이 학원 등록 (자녀 1명당)", "cost": 100, "perChild": True},
]

# ── 쳇바퀴 (22칸) ────────────────────────────────────
RAT_BOARD = [
    "payday", "deal", "spend", "deal", "charity", "deal",
    "payday", "deal", "market", "deal", "child",
    "payday", "deal", "spend", "deal", "jobloss", "deal",
    "payday", "market", "deal", "spend", "market",
]

SPACE_NAMES = {
    "payday": "월급날", "deal": "기회", "spend": "소비", "charity": "기부",
    "market": "시장", "child": "아기 탄생", "jobloss": "실직",
}
RAT_CARD_DECKS = {"market": ("market",), "spend": ("spend",), "deal": ("small", "big")}

# ── 패스트트랙 ──────────────────────────────────────────
_FAST_EVENTS = [
    {"type": "payday"},
    {"type": "invest", "name": "물류창고", "cost": 15000, "cf": 1200},
    {"type": "crisis", "name": "세무조사"},
    {"type": "invest", "name": "수제맥주 양조장", "cost": 10000, "cf": 800},
    {"type": "venture", "name": "바이오 벤처", "cost": 5000, "need": 5, "cf": 5000},
    {"type": "payday"},
    {"type": "invest", "name": "쇼핑몰 지분", "cost": 30000, "cf": 2500},
    {"type": "crisis", "name": "소송"},
    {"type": "invest", "name": "태양광 발전소", "cost": 20000, "cf": 1600},
    {"type": "venture", "name": "영화 제작 투자", "cost": 10000, "need": 4, "cf": 2500},
    {"type": "payday"},
    {"type": "invest", "name": "호텔 리모델링", "cost": 50000, "cf": 4500},
    {"type": "invest", "name": "앱 스타트업 인수", "cost": 25000, "cf": 2200},
    {"type": "payday"},
    {"type": "invest", "name": "골프 연습장", "cost": 12000, "cf": 900},
]


def _build_fast_board():
    """투자 및 월급날 사이에 모든 꿈 칸을 고르게 배치한다."""
    board = []
    for index, event in enumerate(_FAST_EVENTS):
        board.append(event)
        start = index * len(DREAMS) // len(_FAST_EVENTS)
        end = (index + 1) * len(DREAMS) // len(_FAST_EVENTS)
        board.extend({"type": "dream", "dream": dream["id"]} for dream in DREAMS[start:end])
    return board


FAST_BOARD = _build_fast_board()
FAST_ROUND_UNIT = _from_dollars(1_000)   # 진입 시 불로소득의 반올림 단위
FAST_MULTIPLIER = 100
FAST_GOAL = _from_dollars(50_000)       # 초기 현금흐름에서 이만큼 늘리면 승리
