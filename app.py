from flask import Flask, render_template, request, redirect, url_for
from flask import Response
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from hmac import compare_digest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from decimal import Decimal, InvalidOperation
from flask import jsonify
import os

load_dotenv()

app = Flask(__name__)


@app.before_request
def require_login():
    username = os.getenv("SITE_USERNAME")
    password = os.getenv("SITE_PASSWORD")

    if not username or not password:
        if os.getenv("RENDER"):
            return "Login configuration missing", 503
        return None

    auth = request.authorization

    if auth and compare_digest(
        (auth.username or "").encode(), username.encode()
    ) and compare_digest(
        (auth.password or "").encode(), password.encode()
    ):
        return None

    return Response(
        "Login required",
        401,
        {"WWW-Authenticate": 'Basic realm="Poker System"'}
    )

# Supabase PostgreSQL 連線設定
database_url = os.environ["DATABASE_URL"].replace(
    "postgresql://", "postgresql+psycopg2://", 1
)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "connect_args": {
        "sslmode": "require",
        "connect_timeout": 10
    }
}

db = SQLAlchemy(app)

class Hand(db.Model):

    __tablename__ = "hands"

    hand_id = db.Column(
        db.Integer,
        primary_key=True
    )

    tournament_id = db.Column(
        db.Integer
    )

    blind_level = db.Column(
        db.String(20)
    )

    pot_amount = db.Column(
        db.Integer
    )

    winner_id = db.Column(
        db.Integer
    )


# 牌局參與玩家資料表
class PlayerHand(db.Model):

    __tablename__ = "player_hands"

    hand_id = db.Column(
        db.Integer,
        db.ForeignKey("hands.hand_id"),
        primary_key=True
    )

    player_id = db.Column(
        db.Integer,
        db.ForeignKey("players.player_id"),
        primary_key=True
    )

    seat_number = db.Column(
        db.SmallInteger,
        nullable=True
    )

    starting_stack = db.Column(
        db.Numeric,
        nullable=False,
        server_default="0"
    )

    hole_card_1 = db.Column(
        db.CHAR,
        nullable=True
    )

    hole_card_2 = db.Column(
        db.CHAR,
        nullable=True
    )

class Action(db.Model):
    __tablename__ = "actions"

    action_id = db.Column(db.Integer, primary_key=True)
    hand_id = db.Column(db.Integer)
    player_id = db.Column(db.Integer)
    round_name = db.Column(db.String(20))
    action_type = db.Column(db.String(20))
    amount = db.Column(db.Integer)

# 建立玩家資料表模型
class Player(db.Model):

    __tablename__ = "players"

    player_id = db.Column(
        db.Integer,
        primary_key=True
    )

    player_name = db.Column(
        db.String(50)
    )

    country = db.Column(
        db.String(50)
    )


# EV 歷史紀錄資料庫模型
class EVHistory(db.Model):

    __tablename__ = "ev_history"

    id = db.Column(
        db.BigInteger,
        primary_key=True
    )

    pot_size = db.Column(db.Numeric(14, 2), nullable=False)

    call_amount = db.Column(db.Numeric(14, 2), nullable=False)

    equity = db.Column(db.Numeric(5, 2), nullable=False)

    pot_odds = db.Column(db.Numeric(5, 2), nullable=False)

    ev = db.Column(db.Numeric(14, 2), nullable=False)

    created_at = db.Column(
        db.DateTime(timezone=True),
        server_default=db.func.now(),
        nullable=False
    )




# 首頁


@app.route("/")
def home():

    player_count = Player.query.count()
    hand_count = Hand.query.count()
    action_count = Action.query.count()

    # EV 歷史統計
    ev_count = EVHistory.query.count()

    avg_ev = db.session.query(
        db.func.avg(EVHistory.ev)
    ).scalar()

    avg_ev = round(float(avg_ev or 0), 2)

    # 最近 30 筆 EV 紀錄
    ev_records = EVHistory.query.order_by(
        EVHistory.id.desc()
    ).limit(30).all()

    ev_records.reverse()

    chart_labels = [
        str(record.id)
        for record in ev_records
    ]

    chart_values = [
        float(record.ev)
        for record in ev_records
    ]

    return render_template(
        "index.html",
        player_count=player_count,
        hand_count=hand_count,
        action_count=action_count,
        ev_count=ev_count,
        avg_ev=avg_ev,
        chart_labels=chart_labels,
        chart_values=chart_values
    )





# 玩家資料頁
@app.route("/players")
def players():

    data = Player.query.all()

    return render_template(
        "players.html",
        players=data
    )

@app.route("/hands")
def hands():

    data = Hand.query.all()

    return render_template(
        "hands.html",
        hands=data
    )


@app.route("/add_hand", methods=["GET", "POST"])
def add_hand():

    # 讀取所有比賽資料
    tournaments = db.session.execute(
        text("""
            SELECT tournament_id, tournament_name
            FROM public.tournaments
            ORDER BY tournament_id
        """)
    ).mappings().all()

    # 讀取所有玩家資料
    players = Player.query.order_by(
        Player.player_id
    ).all()

    error = None

    if request.method == "POST":

        try:

            tournament_id = int(
                request.form.get("tournament_id", "")
            )

            blind_level = request.form.get(
                "blind_level", ""
            ).strip()

            pot = request.form.get(
                "pot_amount", ""
            ).strip()

            winner = request.form.get(
                "winner_id", ""
            ).strip()

            pot_amount = (
                int(pot)
                if pot not in ("", "None")
                else None
            )

            winner_id = (
                int(winner)
                if winner not in ("", "None")
                else None
            )

            # 驗證比賽 ID
            valid_tournaments = [
                t["tournament_id"]
                for t in tournaments
            ]

            if tournament_id not in valid_tournaments:
                raise ValueError("選擇的比賽不存在")

            # 驗證玩家 ID
            valid_players = [
                p.player_id
                for p in players
            ]

            if (
                winner_id is not None
                and winner_id not in valid_players
            ):
                raise ValueError("選擇的玩家不存在")

            # 驗證盲注
            if not blind_level:
                raise ValueError("請輸入盲注")

            # 驗證底池金額
            if pot_amount is None:
                raise ValueError("請輸入底池金額")

            if pot_amount < 0:
                raise ValueError("底池金額不能小於 0")

            # 建立新牌局
            hand = Hand(

                tournament_id=tournament_id,

                blind_level=blind_level,

                pot_amount=pot_amount,

                winner_id=winner_id

            )

            db.session.add(hand)

            db.session.commit()

            return redirect("/hands")

        except ValueError as e:

            db.session.rollback()

            error = str(e)

        except IntegrityError:

            db.session.rollback()

            error = "資料不符合資料庫限制，請重新確認。"

    return render_template(
        "add_hand.html",
        tournaments=tournaments,
        players=players,
        error=error
    )


@app.route("/actions")
def actions():

    data = Action.query.all()

    return render_template(
        "actions.html",
        actions=data
    )


@app.route("/add_player", methods=["GET", "POST"])
def add_player():

    if request.method == "POST":

        player = Player(
            player_name=request.form["player_name"],
            country=request.form["country"]
        )

        db.session.add(player)
        db.session.commit()

        return redirect("/players")

    return render_template("add_player.html")

@app.route("/edit_player/<int:id>", methods=["GET","POST"])
def edit_player(id):

    player = Player.query.get(id)


    if request.method == "POST":

        player.player_name = request.form["player_name"]

        player.country = request.form["country"]


        db.session.commit()

        return redirect("/players")


    return render_template(
        "edit_player.html",
        player=player
    )


@app.route("/delete_player/<int:id>")
def delete_player(id):

    player = Player.query.get(id)

    db.session.delete(player)

    db.session.commit()

    return redirect("/players")


@app.route("/edit_hand/<int:id>", methods=["GET", "POST"])
def edit_hand(id):

    hand = Hand.query.get_or_404(id)

    # 讀取所有比賽資料
    tournaments = db.session.execute(
        text("""
            SELECT tournament_id, tournament_name
            FROM public.tournaments
            ORDER BY tournament_id
        """)
    ).mappings().all()

    # 讀取所有玩家資料
    players = Player.query.order_by(
        Player.player_id
    ).all()

    error = None

    if request.method == "POST":

        try:

            tournament_id = int(
                request.form["tournament_id"]
            )

            blind_level = request.form[
                "blind_level"
            ].strip()

            pot = request.form.get(
                "pot_amount", ""
            ).strip()

            winner = request.form.get(
                "winner_id", ""
            ).strip()

            pot_amount = (
                int(pot)
                if pot not in ("", "None")
                else None
            )

            winner_id = (
                int(winner)
                if winner not in ("", "None")
                else None
            )

            # 驗證比賽 ID
            valid_tournaments = [
                t["tournament_id"]
                for t in tournaments
            ]

            if tournament_id not in valid_tournaments:
                raise ValueError("選擇的比賽不存在")

            # 驗證玩家 ID
            valid_players = [
                p.player_id
                for p in players
            ]

            if (
                winner_id is not None
                and winner_id not in valid_players
            ):
                raise ValueError("選擇的玩家不存在")

            # 驗證底池金額
            if pot_amount is not None and pot_amount < 0:
                raise ValueError("底池金額不能小於 0")

            # 更新牌局資料
            hand.tournament_id = tournament_id
            hand.blind_level = blind_level
            hand.pot_amount = pot_amount
            hand.winner_id = winner_id

            db.session.commit()

            return redirect("/hands")

        except ValueError as e:

            db.session.rollback()

            error = str(e)

        except IntegrityError:

            db.session.rollback()

            error = "資料不符合資料庫限制，請重新確認。"

    return render_template(
        "edit_hand.html",
        hand=hand,
        tournaments=tournaments,
        players=players,
        error=error
    )


@app.route("/delete_hand/<int:id>")
def delete_hand(id):

    hand = Hand.query.get(id)


    if hand:

        db.session.delete(hand)

        db.session.commit()


    return redirect("/hands")


@app.route("/add_action", methods=["GET", "POST"])
def add_action():

    # 讀取所有牌局
    hands = Hand.query.order_by(
        Hand.hand_id
    ).all()

    # 讀取所有玩家
    players = Player.query.order_by(
        Player.player_id
    ).all()

    error = None

    if request.method == "POST":

        try:

            hand_id = int(
                request.form.get("hand_id", "")
            )

            player_id = int(
                request.form.get("player_id", "")
            )

            round_name = request.form.get(
                "round_name", ""
            ).strip()

            action_type = request.form.get(
                "action_type", ""
            ).strip()

            amount = Decimal(
                request.form.get("amount", "").strip()
            )

            # 驗證牌局
            if hand_id not in [
                h.hand_id for h in hands
            ]:
                raise ValueError("選擇的牌局不存在")

            # 驗證玩家
            if player_id not in [
                p.player_id for p in players
            ]:
                raise ValueError("選擇的玩家不存在")

            # 驗證玩家是否參與此牌局
            participation = db.session.get(
               PlayerHand,
               (hand_id, player_id)
            )

            if participation is None:
               raise ValueError(
                  "此玩家尚未參與這場牌局，請先新增參與紀錄"
            )
            # 驗證回合
            if not round_name:
                raise ValueError("請選擇牌局回合")

            # 驗證行動
            if not action_type:
                raise ValueError("請選擇行動類型")

            # 驗證金額
            if not amount.is_finite() or amount < 0:
                raise ValueError("請輸入有效且非負數的金額")

            # 建立新行動紀錄
            action = Action(

                hand_id=hand_id,

                player_id=player_id,

                round_name=round_name,

                action_type=action_type,

                amount=amount

            )

            db.session.add(action)

            db.session.commit()

            return redirect("/actions")

        except InvalidOperation:

            db.session.rollback()

            error = "請輸入正確的金額"

        except ValueError as e:

            db.session.rollback()

            error = str(e)

        except IntegrityError as e:

            db.session.rollback()

            print("新增行動錯誤：", e.orig)

            error = "資料不符合資料庫限制，請重新確認。"

    return render_template(
        "add_action.html",
        hands=hands,
        players=players,
        error=error
    )

@app.route("/api/hand_players/<int:hand_id>")
def get_hand_players(hand_id):

    Hand.query.get_or_404(hand_id)

    players = (
        db.session.query(Player)
        .join(
            PlayerHand,
            Player.player_id == PlayerHand.player_id
        )
        .filter(
            PlayerHand.hand_id == hand_id
        )
        .order_by(Player.player_id)
        .all()
    )

    return jsonify([
        {
            "player_id": p.player_id,
            "player_name": p.player_name
        }
        for p in players
    ])


@app.route("/edit_action/<int:id>", methods=["GET", "POST"])
def edit_action(id):

    action = Action.query.get_or_404(id)

    # 讀取所有牌局
    hands = Hand.query.order_by(
        Hand.hand_id
    ).all()

    # 讀取所有玩家
    players = Player.query.order_by(
        Player.player_id
    ).all()

    error = None

    if request.method == "POST":

        try:

            hand_id = int(
                request.form.get("hand_id", "")
            )

            player_id = int(
                request.form.get("player_id", "")
            )

            round_name = request.form.get(
                "round_name", ""
            ).strip()

            action_type = request.form.get(
                "action_type", ""
            ).strip()

            amount = Decimal(
                request.form.get("amount", "").strip()
            )

            # 驗證牌局 ID
            valid_hands = [
                h.hand_id for h in hands
            ]

            if hand_id not in valid_hands:
                raise ValueError("選擇的牌局不存在")

            # 驗證玩家 ID
            valid_players = [
                p.player_id for p in players
            ]

            if player_id not in valid_players:
                raise ValueError("選擇的玩家不存在")

            # 驗證玩家是否參與此牌局
            participation = db.session.get(
                PlayerHand,
                (hand_id, player_id)
            )

            if participation is None:

                raise ValueError(
                    "此玩家尚未參與這場牌局，請先新增參與紀錄"
                )

            # 驗證回合
            if not round_name:
                raise ValueError("請選擇回合")

            # 驗證行動類型
            if not action_type:
                raise ValueError("請選擇行動類型")

            # 驗證金額
            if not amount.is_finite() or amount < 0:

                raise ValueError(
                    "請輸入有效且非負數的金額"
                )

            # 更新資料
            action.hand_id = hand_id

            action.player_id = player_id

            action.round_name = round_name

            action.action_type = action_type

            action.amount = amount

            # 儲存至 Supabase
            db.session.commit()

            return redirect("/actions")

        except InvalidOperation:

            db.session.rollback()

            error = "請輸入正確的金額"

        except ValueError as e:

            db.session.rollback()

            error = str(e)

        except IntegrityError:

            db.session.rollback()

            error = "資料不符合資料庫限制，請重新確認。"

    return render_template(
        "edit_action.html",
        action=action,
        hands=hands,
        players=players,
        error=error
    )


@app.route("/delete_action/<int:id>")
def delete_action(id):

    action = Action.query.get(id)


    if action:

        db.session.delete(action)

        db.session.commit()


    return redirect("/actions")


@app.route("/ev", methods=["GET", "POST"])
def ev():

    import math

    result = None
    error = None

    if request.method == "POST":

        try:

            pot = float(request.form["pot_size"])
            call = float(request.form["call_amount"])
            equity_percent = float(request.form["equity"])

            # 檢查輸入資料
            if (
                not all(math.isfinite(v) for v in
                        [pot, call, equity_percent])
                or pot < 0
                or call < 0
                or pot + call <= 0
                or not 0 <= equity_percent <= 100
            ):
                raise ValueError("請輸入正確的金額及勝率")

            pot = round(pot, 2)
            call = round(call, 2)
            equity_percent = round(equity_percent, 2)

            if pot + call <= 0:
                raise ValueError("底池與跟注金額總和必須大於零")

            equity = equity_percent / 100

            # 計算底池賠率
            pot_odds = round(
                call / (pot + call) * 100, 2
            )

            # 計算 EV
            ev_value = round(
                equity * (pot + call) - call, 2
            )

            # 建立 EV 歷史紀錄
            record = EVHistory(
                pot_size=pot,
                call_amount=call,
                equity=equity_percent,
                pot_odds=pot_odds,
                ev=ev_value
            )

            # 儲存至 Supabase
            db.session.add(record)
            db.session.commit()

            result = {
                "pot_odds": pot_odds,
                "ev": ev_value
            }

        except ValueError:
            error = "請輸入有效的金額及勝率"

        except Exception:
            db.session.rollback()
            app.logger.exception("EV 儲存失敗")
            error = "EV 計算或資料儲存失敗"

    
    # 查詢 EV 歷史紀錄
    history = EVHistory.query.order_by(
        EVHistory.id.desc()
    ).all()

    # 統計分析
    ev_count = len(history)

    ev_values = [
        float(record.ev)
        for record in history
    ]

    avg_ev = round(
        sum(ev_values) / ev_count, 2
    ) if ev_count else 0

    max_ev = max(ev_values) if ev_count else 0
    min_ev = min(ev_values) if ev_count else 0

    # 最近 30 筆圖表資料
    chart_records = list(reversed(history[:30]))

    chart_labels = [
        str(record.id)
        for record in chart_records
    ]

    chart_values = [
        float(record.ev)
        for record in chart_records
    ]

    return render_template(
        "ev.html",
        result=result,
        error=error,
        history=history,
        ev_count=ev_count,
        avg_ev=avg_ev,
        max_ev=max_ev,
        min_ev=min_ev,
        chart_labels=chart_labels,
        chart_values=chart_values
    )


# 刪除單筆 EV 歷史紀錄
@app.route("/ev/delete/<int:id>", methods=["POST"])
def delete_ev(id):

    record = EVHistory.query.get_or_404(id)

    db.session.delete(record)
    db.session.commit()

    return redirect(url_for("ev"))



# =====================================
# 牌局參與玩家管理
# =====================================

# 驗證參與玩家表單
def read_player_hand_form():

    seat = request.form.get(
        "seat_number", ""
    ).strip()

    stack = Decimal(
        request.form.get(
            "starting_stack", "0"
        ).strip()
    )

    seat_number = int(seat) if seat else None

    if seat_number is not None:
        if not 1 <= seat_number <= 32767:
            raise ValueError("請輸入有效的座位號碼")

    if not stack.is_finite() or stack < 0:
        raise ValueError("起始籌碼不得小於 0")

    card1 = request.form.get(
        "hole_card_1", ""
    ).strip().upper()

    card2 = request.form.get(
        "hole_card_2", ""
    ).strip().upper()

    for card in [card1, card2]:

        if card and (
            len(card) != 2
            or card[0] not in "23456789TJQKA"
            or card[1] not in "SHDC"
        ):
            raise ValueError("手牌格式錯誤，例如 AS、KH")

    if card1 and card1 == card2:
        raise ValueError("兩張手牌不得相同")

    return {
        "seat_number": seat_number,
        "starting_stack": stack,
        "hole_card_1": card1 or None,
        "hole_card_2": card2 or None
    }


# 查詢牌局參與玩家

@app.route("/player_hands")
def player_hands():

    data = PlayerHand.query.order_by(
        PlayerHand.hand_id,
        PlayerHand.seat_number
    ).all()

    players = Player.query.all()

    player_names = {
        p.player_id: p.player_name
        for p in players
    }

    total_stack = sum(
        p.starting_stack or 0
        for p in data
    )

    hand_count = len({
        p.hand_id for p in data
    })

    return render_template(
        "player_hands.html",
        player_hands=data,
        player_names=player_names,
        total_count=len(data),
        hand_count=hand_count,
        total_stack=total_stack,
        error=request.args.get("error")
    )


# 新增牌局參與玩家

@app.route(
    "/add_player_hand",
    methods=["GET", "POST"]
)
def add_player_hand():

    hands = Hand.query.order_by(
        Hand.hand_id
    ).all()

    players = Player.query.order_by(
        Player.player_id
    ).all()

    error = None

    if request.method == "POST":

        try:

            hand_id = int(
                request.form["hand_id"]
            )

            player_id = int(
                request.form["player_id"]
            )

            if hand_id not in [
                h.hand_id for h in hands
            ]:
                raise ValueError("牌局不存在")

            if player_id not in [
                p.player_id for p in players
            ]:
                raise ValueError("玩家不存在")

            existing = db.session.get(
                PlayerHand,
                (hand_id, player_id)
            )

            if existing:
                raise ValueError(
                    "此玩家已經參與這場牌局"
                )

            values = read_player_hand_form()

            record = PlayerHand(
                hand_id=hand_id,
                player_id=player_id,
                **values
            )

            db.session.add(record)
            db.session.commit()

            return redirect("/player_hands")

        except (ValueError, InvalidOperation) as e:

            db.session.rollback()
            error = str(e)

        except IntegrityError:

            db.session.rollback()
            error = "資料不符合資料庫限制"

    return render_template(
        "add_player_hand.html",
        hands=hands,
        players=players,
        error=error
    )


# 修改牌局參與資料

@app.route(
    "/edit_player_hand/<int:hand_id>/<int:player_id>",
    methods=["GET", "POST"]
)
def edit_player_hand(hand_id, player_id):

    record = PlayerHand.query.get_or_404(
        (hand_id, player_id)
    )

    error = None

    if request.method == "POST":

        try:

            values = read_player_hand_form()

            record.seat_number = values["seat_number"]

            record.starting_stack = values["starting_stack"]

            record.hole_card_1 = values["hole_card_1"]

            record.hole_card_2 = values["hole_card_2"]

            db.session.commit()

            return redirect("/player_hands")

        except (ValueError, InvalidOperation) as e:

            db.session.rollback()
            error = str(e)

        except IntegrityError:

            db.session.rollback()
            error = "修改資料失敗，請確認輸入內容"

    return render_template(
        "edit_player_hand.html",
        record=record,
        error=error
    )


# 單筆刪除牌局參與玩家

@app.route(
    "/delete_player_hand/<int:hand_id>/<int:player_id>",
    methods=["POST"]
)
def delete_player_hand(hand_id, player_id):

    record = PlayerHand.query.get_or_404(
        (hand_id, player_id)
    )

    existing_action = Action.query.filter_by(
        hand_id=hand_id,
        player_id=player_id
    ).first()

    if existing_action:

        return redirect(
            "/player_hands?error=此玩家已有行動紀錄，無法刪除"
        )

    try:

        db.session.delete(record)
        db.session.commit()

    except IntegrityError:

        db.session.rollback()

        return redirect(
            "/player_hands?error=此資料仍有其他關聯紀錄，無法刪除"
        )

    return redirect("/player_hands")



if __name__ == "__main__":
    print("我是新的 app.py")
    app.run(host="0.0.0.0", port=5000)