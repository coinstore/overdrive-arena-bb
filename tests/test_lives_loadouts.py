"""Battle lives and the garage loadout rules (old weapons only)."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import ANY, Mock

from app import App
from anki.track import Piece, START, STRAIGHT, TURN, Track
from game import inputs as I
from game.game import (BATTLE_LIVES, BLASTER_COOLDOWN_S, BLASTER_DAMAGE,
                       MINE_COOLDOWN_S, MINE_DAMAGE, MAX_HP, POWERUPS, WEAPONS,
                       CarState, Game, Loadout)


def make_car(index=0):
    vehicle = SimpleNamespace(model='Test', battery_mv=0, connected=True, on_charger=False,
                              send=Mock(), set_speed=Mock())
    return CarState(vehicle, index, Mock(), 800)


def circuit():
    return Track([Piece(34, START), Piece(36, STRAIGHT), Piece(17, TURN, 'R'),
                  Piece(18, TURN, 'R'), Piece(39, STRAIGHT), Piece(20, TURN, 'R')])


class LoadoutTests(unittest.TestCase):
    def test_garage_and_items_are_the_old_ones(self):
        self.assertEqual(WEAPONS, ("blaster", "mine"))
        self.assertEqual(POWERUPS, ("uturn",))
        self.assertEqual(Loadout().weapon, "blaster")
        self.assertEqual(Loadout().powerup, "uturn")
        app = App.__new__(App)
        app.game = SimpleNamespace(mode="battle")
        self.assertEqual(app.garage_rows(),
                         [("weapon", ("blaster", "mine")), ("powerup", ("uturn",))])
        app.game.mode = "race"
        self.assertEqual(app.garage_rows(), [("powerup", ("uturn",))])

    def test_old_weapon_values_are_unchanged(self):
        self.assertEqual(BLASTER_DAMAGE, 20)
        self.assertEqual(BLASTER_COOLDOWN_S, 1.0)
        self.assertEqual(MINE_DAMAGE, 35)
        self.assertEqual(MINE_COOLDOWN_S, 4.0)

    def test_selected_weapon_is_used_on_x(self):
        game = Game(Mock(), [], circuit(), True, None)
        car = make_car()
        game.fire = Mock()
        game.drop_mine = Mock()
        car.loadout.weapon = "blaster"
        game.use_weapon(car, 10.0)
        game.fire.assert_called_once_with(car, 10.0)
        game.drop_mine.assert_not_called()
        game.fire.reset_mock()
        car.loadout.weapon = "mine"
        game.use_weapon(car, 11.0)
        game.drop_mine.assert_called_once_with(car, 11.0)
        game.fire.assert_not_called()

    def test_x_routes_through_loadout_and_u_turn_stays_a_toggle(self):
        game = Game(Mock(), [], circuit(), True, None)
        car = make_car()
        game.fire = Mock()
        game.drop_mine = Mock()
        source = Mock(spec=I.InputSource)
        source.pressed.side_effect = lambda action: action == I.FIRE
        source.throttle.return_value = 0.0
        source.brake.return_value = 0.0
        source.steer.return_value = 0.0
        source.alive.return_value = True
        car.source = source
        car.u_turn = Mock()
        car.loadout.weapon = "mine"
        game._human(car, .02, 10.0)
        game.drop_mine.assert_called_once_with(car, 10.0)
        game.fire.assert_not_called()

        source.pressed.side_effect = lambda action: action == I.UTURN
        game._human(car, .02, 10.1)
        car.u_turn.assert_called_once()
        self.assertTrue(car.manual_reverse)
        game._human(car, .02, 10.2)
        car.u_turn.assert_called()
        self.assertFalse(car.manual_reverse)


class LifeTests(unittest.TestCase):
    def setUp(self):
        self.cars = [make_car(0), make_car(1)]
        self.game = Game(Mock(), self.cars, circuit(), False, None)
        for car in self.cars:
            car.ai = True
        self.game.mode = "battle"
        self.game._battle_contenders = 2
        self.game.running = True
        self.now = time.monotonic()

    def test_start_value_and_ranking(self):
        self.assertEqual(BATTLE_LIVES, 5)
        self.assertEqual(self.cars[0].lives, 5)
        self.cars[0].ai = self.cars[1].ai = True
        self.cars[0].lives, self.cars[1].lives = 2, 4
        self.assertIs(self.game.ranking()[0], self.cars[1])

    def test_fatal_hit_costs_one_life_and_keeps_the_car_in_the_race(self):
        car = self.cars[0]
        car.hp = 10
        self.game.damage(car, self.cars[1], 20, self.now)
        self.assertEqual(car.lives, 4)
        self.assertFalse(car.eliminated)
        self.assertGreater(car.dead_until, self.now)
        self.assertFalse(self.game.finished)

    def test_start_resets_lives_and_picks_old_ai_items(self):
        car = make_car()
        game = Game(Mock(), [car], circuit(), True, None)
        car.ai = True
        car.grid_state = "placed"
        car.lives = 0
        car.eliminated = True
        game.start()
        self.assertEqual(car.lives, BATTLE_LIVES)
        self.assertFalse(car.eliminated)
        self.assertIn(car.loadout.weapon, WEAPONS)
        self.assertIn(car.loadout.powerup, POWERUPS)

    def test_last_life_eliminates_and_crowns_the_other_car(self):
        car = self.cars[0]
        car.lives = 1
        car.hp = 10
        self.game.damage(car, self.cars[1], 20, self.now)
        self.assertTrue(car.eliminated)
        self.assertEqual(car.lives, 0)
        self.assertEqual(car.dead_until, float("inf"))
        self.assertIs(self.game.winner, self.cars[1])
        self.assertTrue(self.game.finished)

    def test_disconnected_opponent_keeps_its_lives_and_can_win(self):
        self.cars[0].lives = 1
        self.cars[0].hp = 10
        self.cars[1].car.connected = False
        self.game.damage(self.cars[0], self.cars[1], 20, self.now)
        self.assertIs(self.game.winner, self.cars[1])

    def test_eliminated_car_gets_no_input_or_lane_commands(self):
        self.game.track = None
        car = self.cars[0]
        car.eliminated = True
        source = Mock(spec=I.InputSource)
        source.pressed.return_value = True
        source.alive.return_value = True
        car.source = source
        car.snap_lane = Mock()
        car.u_turn = Mock()
        car.apply_lane = Mock()
        car.command_speed = Mock()
        self.game._track_laps = Mock()
        self.game.update_fair_penalties = Mock()
        self.game._resolve_mines = Mock()
        self.game.tick_lights = Mock()
        car.tick_lights = Mock()
        self.game.tick(.02)
        car.command_speed.assert_called_with(0, ANY)
        car.snap_lane.assert_not_called()
        car.u_turn.assert_not_called()
        car.apply_lane.assert_not_called()


if __name__ == '__main__':
    unittest.main()
