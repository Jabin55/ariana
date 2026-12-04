"""게임 데이터: 직업, 카드, 보드. 금액 단위는 모두 '만원'."""

# ── 직업 ────────────────────────────────────────────────
# pay: 월 상환액, debt: 남은 원금
JOBS = [
    {"id": "nurse", "name": "간호사", "salary": 380, "tax": 60, "living": 90, "child": 25, "savings": 750,
     "loans": {"house": (70, 9000), "student": (15, 1500), "car": (20, 900), "card": (15, 500)}},
    {"id": "firefighter", "name": "소방관", "salary": 400, "tax": 62, "living": 95, "child": 25, "savings": 1000,
     "loans": {"house": (75, 9500), "student": (0, 0), "car": (25, 1100), "card": (15, 500)}},
    {"id": "teacher", "name": "초등교사", "salary": 360, "tax": 55, "living": 85, "child": 22, "savings": 1125,
     "loans": {"house": (65, 8500), "student": (10, 1000), "car": (18, 800), "card": (12, 400)}},
    {"id": "busdriver", "name": "버스기사", "salary": 300, "tax": 40, "living": 80, "child": 20, "savings": 875,
     "loans": {"house": (55, 7000), "student": (0, 0), "car": (15, 700), "card": (10, 350)}},
    {"id": "developer", "name": "프로그래머", "salary": 650, "tax": 130, "living": 140, "child": 40, "savings": 1250,
     "loans": {"house": (110, 15000), "student": (20, 2000), "car": (35, 1600), "card": (25, 900)}},
    {"id": "pharmacist", "name": "약사", "salary": 780, "tax": 170, "living": 160, "child": 45, "savings": 1500,
     "loans": {"house": (130, 18000), "student": (30, 3000), "car": (40, 1800), "card": (30, 1000)}},
    {"id": "accountant", "name": "회계사", "salary": 700, "tax": 150, "living": 150, "child": 42, "savings": 1250,
     "loans": {"house": (120, 16000), "student": (25, 2500), "car": (38, 1700), "card": (25, 900)}},
    {"id": "designer", "name": "디자이너", "salary": 330, "tax": 48, "living": 90, "child": 22, "savings": 750,
     "loans": {"house": (60, 7500), "student": (12, 1200), "car": (15, 700), "card": (18, 600)}},
    {"id": "doctor", "name": "의사", "salary": 1300, "tax": 330, "living": 240, "child": 70, "savings": 1000,
     "loans": {"house": (220, 30000), "student": (60, 6000), "car": (70, 3200), "card": (40, 1500)}},
    {"id": "courier", "name": "택배기사", "salary": 280, "tax": 35, "living": 75, "child": 20, "savings": 750,
     "loans": {"house": (50, 6500), "student": (0, 0), "car": (20, 900), "card": (10, 350)}},
    {"id": "officer", "name": "행정 공무원", "salary": 340, "tax": 50, "living": 85, "child": 22, "savings": 1000,
     "loans": {"house": (62, 8000), "student": (8, 800), "car": (17, 750), "card": (12, 400)}},
    {"id": "pilot", "name": "항공기 조종사", "salary": 1000, "tax": 250, "living": 210, "child": 60, "savings": 1250,
     "loans": {"house": (180, 25000), "student": (30, 3000), "car": (60, 2700), "card": (35, 1200)}},
    # 추가 직업의 달러 금액은 게임용 고정 환율(1달러 = 1,400원)로 환산했다.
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

BANK_UNIT = 100        # 은행 대출 단위
BANK_RATE = 10         # 대출 100당 월 이자 10 (월 10%)
MAX_CHILDREN = 3
CHARITY_TURNS = 3
JOBLOSS_SKIP = 2

# ── 꿈 ─────────────────────────────────────────────────
DREAMS = [
    {"id": "world", "name": "세계 일주", "cost": 20000},
    {"id": "farm", "name": "시골 전원주택", "cost": 30000},
    {"id": "yacht", "name": "요트 구입", "cost": 50000},
    {"id": "space", "name": "우주 여행", "cost": 60000},
    {"id": "fund", "name": "장학재단 설립", "cost": 80000},
    {"id": "museum", "name": "미술관 개관", "cost": 100000},
]

# ── 주식 종목 ───────────────────────────────────────────
STOCKS = {
    "HB": "한빛전자",
    "PR": "푸른제약",
    "SB": "새벽식품",
    "GB": "금빛은행",
}

# ── 작은 기회 ───────────────────────────────────────────
# type: stock | asset | split | delist
# asset kind: 시장 카드에서 매수 제안과 짝을 맞추는 키
def _stock(sym, price, n):
    return [{"type": "stock", "symbol": sym, "price": price} for _ in range(n)]


SMALL_DEALS = (
    _stock("HB", 1, 2) + _stock("HB", 2, 2) + _stock("HB", 3, 1) + _stock("HB", 4, 1) + _stock("HB", 5, 1)
    + _stock("PR", 1, 2) + _stock("PR", 2, 1) + _stock("PR", 3, 2) + _stock("PR", 5, 1)
    + _stock("SB", 1, 1) + _stock("SB", 2, 2) + _stock("SB", 4, 2)
    + _stock("GB", 2, 2) + _stock("GB", 3, 2) + _stock("GB", 4, 1)
    + [
        {"type": "split", "symbol": "HB", "text": "한빛전자 주식 2:1 분할! 보유자 전원 주식 수가 2배가 됩니다."},
        {"type": "split", "symbol": "SB", "text": "새벽식품 주식 2:1 분할! 보유자 전원 주식 수가 2배가 됩니다."},
        {"type": "delist", "symbol": "PR", "text": "푸른제약 임상 실패로 상장 폐지! 보유자 전원 주식이 사라집니다."},
    ]
    + [{"type": "asset", "kind": "oneroom", "name": "원룸 오피스텔", "cost": 9000, "down": 900, "cf": 40,
        "text": "역세권 원룸. 세입자가 이미 살고 있어요."} for _ in range(3)]
    + [{"type": "asset", "kind": "villa", "name": "투룸 빌라", "cost": 12000, "down": 1200, "cf": 50,
        "text": "오래됐지만 관리가 잘 된 빌라입니다."} for _ in range(2)]
    + [
        {"type": "asset", "kind": "villa", "name": "급매 투룸 빌라", "cost": 10000, "down": 800, "cf": 60,
         "text": "집주인이 급하게 이사 가며 싸게 내놓았어요."},
        {"type": "asset", "kind": "villa", "name": "외곽 투룸 빌라", "cost": 11000, "down": 1100, "cf": -5,
         "text": "싸 보이지만 공실이 잦아 월 현금흐름이 마이너스예요."},
        {"type": "asset", "kind": "land", "name": "개발 예정지 토지", "cost": 2000, "down": 2000, "cf": 0,
         "text": "지금은 수입이 없지만 개발되면 값이 오를 수도 있어요."},
        {"type": "asset", "kind": "land", "name": "농지 한 필지", "cost": 1500, "down": 1500, "cf": 0,
         "text": "수입은 없어요. 시장에서 팔 기회를 노려 보세요."},
        {"type": "asset", "kind": "vending", "name": "자판기 사업", "cost": 500, "down": 500, "cf": 30,
         "text": "학교 앞 자판기 3대. 매달 조금씩 수입이 들어와요."},
        {"type": "asset", "kind": "vending", "name": "인형뽑기 기계", "cost": 400, "down": 400, "cf": 20,
         "text": "상가 입구에 기계 2대를 둡니다."},
        {"type": "asset", "kind": "gold", "name": "금 10돈", "cost": 300, "down": 300, "cf": 0,
         "text": "현금흐름은 없지만 금값이 오르면 팔 수 있어요."},
        {"type": "asset", "kind": "gold", "name": "금 10돈", "cost": 250, "down": 250, "cf": 0,
         "text": "금값이 내렸을 때 사 두는 것도 방법이에요."},
    ]
)

# ── 큰 기회 ─────────────────────────────────────────────
BIG_DEALS = [
    {"type": "asset", "kind": "multi", "name": "4세대 다가구주택", "cost": 60000, "down": 3000, "cf": 300,
     "text": "네 가구가 월세를 내는 건물입니다."},
    {"type": "asset", "kind": "multi", "name": "6세대 다가구주택", "cost": 85000, "down": 4000, "cf": 440,
     "text": "대학가 근처라 공실이 거의 없어요."},
    {"type": "asset", "kind": "multi", "name": "8세대 원룸 건물", "cost": 100000, "down": 5000, "cf": 560,
     "text": "관리비 부담이 있지만 수입이 큽니다."},
    {"type": "asset", "kind": "multi", "name": "노후 다가구주택", "cost": 50000, "down": 2500, "cf": 120,
     "text": "수리비가 많이 들어 현금흐름이 작아요."},
    {"type": "asset", "kind": "shop", "name": "1층 상가", "cost": 80000, "down": 4000, "cf": 500,
     "text": "편의점이 장기 임차 중인 상가입니다."},
    {"type": "asset", "kind": "shop", "name": "신축 상가 분양", "cost": 70000, "down": 2500, "cf": -30,
     "text": "아직 임차인이 없어 대출 이자만 나가요."},
    {"type": "asset", "kind": "cafe", "name": "동네 카페 인수", "cost": 5000, "down": 2500, "cf": 240,
     "text": "단골이 많은 카페를 인수합니다. 직원이 운영해요."},
    {"type": "asset", "kind": "cafe", "name": "프랜차이즈 분식점", "cost": 7000, "down": 2000, "cf": 220,
     "text": "본사 지원이 있는 분식점입니다."},
    {"type": "asset", "kind": "carwash", "name": "셀프 세차장", "cost": 8000, "down": 1500, "cf": 300,
     "text": "무인 운영 세차장. 주말에 손님이 몰려요."},
    {"type": "asset", "kind": "parking", "name": "도심 주차장 부지", "cost": 30000, "down": 2000, "cf": 160,
     "text": "주차장으로 쓰다가 나중에 개발할 수도 있어요."},
    {"type": "asset", "kind": "laundry", "name": "코인 빨래방", "cost": 6000, "down": 1200, "cf": 200,
     "text": "원룸촌 한가운데 있는 빨래방입니다."},
    {"type": "asset", "kind": "multi", "name": "경매 다가구주택", "cost": 40000, "down": 2000, "cf": 260,
     "text": "경매로 시세보다 싸게 나왔어요."},
]

KIND_NAMES = {
    "oneroom": "원룸 오피스텔", "villa": "투룸 빌라", "land": "토지", "vending": "자판기·기계",
    "gold": "금", "multi": "다가구주택", "shop": "상가", "cafe": "카페·음식점", "carwash": "세차장",
    "parking": "주차장", "laundry": "빨래방",
}

# ── 시장 카드 ───────────────────────────────────────────
# offer: 해당 kind 자산을 price에 팔 수 있음 (대출 원금은 갚고 남는 돈을 받음)
# boost: 해당 kind 자산 현금흐름 +amount (영구)
# repair: 해당 kind를 가진 '현재 플레이어'만 1채당 amount 지출
# none: 아무 일 없음
MARKET_CARDS = [
    {"type": "offer", "kind": "oneroom", "price": 13000, "text": "신혼부부가 원룸 오피스텔을 찾고 있어요."},
    {"type": "offer", "kind": "oneroom", "price": 11000, "text": "투자자가 원룸 오피스텔을 사고 싶어 해요."},
    {"type": "offer", "kind": "villa", "price": 17000, "text": "재개발 소식! 투룸 빌라 매수 문의가 몰립니다."},
    {"type": "offer", "kind": "villa", "price": 14000, "text": "투룸 빌라를 사려는 사람이 나타났어요."},
    {"type": "offer", "kind": "land", "price": 8000, "text": "토지에 신도시 개발이 확정됐어요!"},
    {"type": "offer", "kind": "land", "price": 4000, "text": "공장 부지를 찾는 회사가 토지를 사겠대요."},
    {"type": "offer", "kind": "gold", "price": 600, "text": "금값 폭등! 금 10돈을 600에 팔 수 있어요."},
    {"type": "offer", "kind": "gold", "price": 450, "text": "금값이 올랐어요. 금 10돈을 450에 팔 수 있어요."},
    {"type": "offer", "kind": "multi", "price": 110000, "text": "부동산 회사가 다가구주택을 통째로 사겠대요."},
    {"type": "offer", "kind": "multi", "price": 90000, "text": "다가구주택 매수 희망자가 나타났어요."},
    {"type": "offer", "kind": "shop", "price": 120000, "text": "대기업이 1층 상가를 사려고 해요."},
    {"type": "offer", "kind": "cafe", "price": 15000, "text": "카페·음식점을 인수하겠다는 사람이 나타났어요."},
    {"type": "offer", "kind": "carwash", "price": 20000, "text": "세차장 체인이 세차장 인수를 제안했어요."},
    {"type": "offer", "kind": "parking", "price": 60000, "text": "주차장 부지에 오피스텔 개발 계획! 높은 값에 팔 수 있어요."},
    {"type": "offer", "kind": "laundry", "price": 12000, "text": "빨래방을 사겠다는 사람이 나타났어요."},
    {"type": "offer", "kind": "vending", "price": 1200, "text": "자판기·기계를 사겠다는 업체가 있어요."},
    {"type": "boost", "kind": "vending", "amount": 10, "text": "자판기·기계 수익이 늘었어요! 보유자 전원 1대당 월 +10."},
    {"type": "boost", "kind": "cafe", "amount": 20, "text": "동네 맛집으로 소문났어요! 카페·음식점 보유자 전원 월 +20."},
    {"type": "repair", "kind": "multi", "amount": 500, "text": "다가구주택 보일러 고장! 보유한 경우 1채당 500을 냅니다."},
    {"type": "repair", "kind": "villa", "amount": 200, "text": "빌라 누수 수리! 보유한 경우 1채당 200을 냅니다."},
    {"type": "none", "text": "부동산 시장이 조용합니다. 아무 일도 일어나지 않았어요."},
]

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

# ── 월급 트랙 (22칸) ────────────────────────────────────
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

# ── 자유 트랙 (20칸) ────────────────────────────────────
FAST_BOARD = [
    {"type": "payday"},
    {"type": "invest", "name": "물류창고", "cost": 15000, "cf": 1200},
    {"type": "dream", "dream": "world"},
    {"type": "crisis", "name": "세무조사", "effect": "half"},
    {"type": "invest", "name": "수제맥주 양조장", "cost": 10000, "cf": 800},
    {"type": "dream", "dream": "farm"},
    {"type": "venture", "name": "바이오 벤처", "cost": 5000, "need": 5, "cf": 5000},
    {"type": "payday"},
    {"type": "dream", "dream": "yacht"},
    {"type": "invest", "name": "쇼핑몰 지분", "cost": 30000, "cf": 2500},
    {"type": "crisis", "name": "소송", "effect": "quarter"},
    {"type": "invest", "name": "태양광 발전소", "cost": 20000, "cf": 1600},
    {"type": "dream", "dream": "space"},
    {"type": "venture", "name": "영화 제작 투자", "cost": 10000, "need": 4, "cf": 2500},
    {"type": "payday"},
    {"type": "invest", "name": "호텔 리모델링", "cost": 50000, "cf": 4500},
    {"type": "dream", "dream": "fund"},
    {"type": "invest", "name": "앱 스타트업 인수", "cost": 25000, "cf": 2200},
    {"type": "dream", "dream": "museum"},
    {"type": "invest", "name": "골프 연습장", "cost": 12000, "cf": 900},
]

FAST_MULTIPLIER = 10    # 자유 트랙 진입 시 자유 현금흐름 = 불로소득 × 10
FAST_GOAL = 3000        # 자유 현금흐름을 이만큼 늘리면 승리
