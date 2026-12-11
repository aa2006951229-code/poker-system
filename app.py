from flask import Flask, render_template, request, redirect
from flask import Response
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from hmac import compare_digest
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



# 首頁
@app.route("/")
def home():

    return render_template(
        "index.html"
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

@app.route("/add_hand", methods=["GET","POST"])
def add_hand():

    if request.method == "POST":

        hand = Hand(

            tournament_id=request.form["tournament_id"],

            blind_level=request.form["blind_level"],

            pot_amount=request.form["pot_amount"],

            winner_id=request.form["winner_id"]

        )


        db.session.add(hand)

        db.session.commit()


        return redirect("/hands")


    return render_template("add_hand.html")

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

@app.route("/edit_hand/<int:id>", methods=["GET","POST"])
def edit_hand(id):

    hand = Hand.query.get(id)


    if request.method == "POST":

        hand.tournament_id = request.form["tournament_id"]

        hand.blind_level = request.form["blind_level"]

        pot = request.form.get("pot_amount", "").strip()
        winner = request.form.get("winner_id", "").strip()

        hand.pot_amount = int(pot) if pot not in ("", "None") else None
        hand.winner_id = int(winner) if winner not in ("", "None") else None


        db.session.commit()


        return redirect("/hands")


    return render_template(
        "edit_hand.html",
        hand=hand
    )

@app.route("/delete_hand/<int:id>")
def delete_hand(id):

    hand = Hand.query.get(id)


    if hand:

        db.session.delete(hand)

        db.session.commit()


    return redirect("/hands")

@app.route("/add_action", methods=["GET","POST"])
def add_action():

    if request.method == "POST":

        action = Action(

            hand_id=request.form["hand_id"],

            player_id=request.form["player_id"],

            round_name=request.form["round_name"],

            action_type=request.form["action_type"],

            amount=request.form["amount"]

        )


        db.session.add(action)

        db.session.commit()


        return redirect("/actions")


    return render_template("add_action.html")

@app.route("/edit_action/<int:id>", methods=["GET","POST"])
def edit_action(id):

    action = Action.query.get(id)


    if request.method == "POST":

        action.hand_id = request.form["hand_id"]

        action.player_id = request.form["player_id"]

        action.round_name = request.form["round_name"]

        action.action_type = request.form["action_type"]

        action.amount = request.form["amount"]


        db.session.commit()


        return redirect("/actions")


    return render_template(
        "edit_action.html",
        action=action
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

    result = None

    if request.method == "POST":

        pot = float(request.form["pot_size"])
        call = float(request.form["call_amount"])
        equity = float(request.form["equity"]) / 100

        pot_odds = round(call / (pot + call) * 100, 2)

        ev = round((equity * (pot + call)) - call, 2)

        result = {
            "pot_odds": pot_odds,
            "ev": ev
        }

    return render_template("ev.html", result=result)

if __name__ == "__main__":
    print("我是新的 app.py")
    app.run(host="0.0.0.0", port=5000)