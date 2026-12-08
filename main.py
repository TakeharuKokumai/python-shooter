"""サッカー・フリーキック（イーフト風のFK場面のみ）。

操作:
  マウス / 矢印キー ... 狙う方向（左右・高さ）
  A / S ... インカーブ / アウトカーブ
  スペース / 左クリック長押し ... 強さを溜めて離すとキック
  1 / 2 / 3 ... キーパーの強さ（弱い / 普通 / 強い）
  R ... 全キック終了後にリスタート
  ESC ... 終了
"""

from __future__ import annotations

import math
import random
import sys

import pygame

WIDTH, HEIGHT = 960, 640
FPS = 60

GOAL_Z = 22.0
GOAL_HALF_W = 3.66
GOAL_H = 2.44
POST_R = 0.11
WALL_Z = 9.15

CAM_NEAR_Z = -3.0
CAM_FAR_Z = GOAL_Z + 4.0
CAM_NEAR_SY = HEIGHT - 92
CAM_FAR_SY = 128
CAM_NEAR_HALF_PX = WIDTH * 0.44
CAM_FAR_HALF_PX = WIDTH * 0.30
CAM_WORLD_HALF = 14.0
GRAVITY = 9.8
DRAG = 0.007
MAGNUS = 0.078
BOUNCE = 0.38
FRICTION = 0.72
MIN_POWER = 16.0
MAX_POWER = 36.0
SWEET_MIN = 0.46
SWEET_MAX = 0.72
KNUCKLE_CURVE = 0.12
KNUCKLE_POWER = 0.88

KEEPER_DIFFICULTIES = {
    "弱い": (0.38, (0.38, 0.58)),
    "普通": (0.65, (0.22, 0.4)),
    "強い": (0.92, (0.1, 0.22)),
}

PITCH = (34, 122, 58)
PITCH_STRIPE = (30, 108, 52)
SKY_TOP = (92, 168, 230)
SKY_BOT = (196, 224, 248)
WHITE = (245, 246, 250)
SHADOW = (20, 60, 30)
SKIN = (235, 196, 150)
GK_SHIRT = (250, 200, 40)
GK_SHORTS = (30, 50, 90)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def shot_from_gauge(yaw: float, pitch: float, gauge: float) -> tuple[float, float, float]:
    power = MIN_POWER + gauge * (MAX_POWER - MIN_POWER)
    over = max(0.0, gauge - SWEET_MAX)
    under = max(0.0, SWEET_MIN - gauge)
    kick_pitch = clamp(pitch + over * 0.62 - under * 0.10, 0.03, 0.72)
    kick_power = power * (0.78 + 0.22 * gauge)
    return yaw, kick_pitch, kick_power


def predict_path(
    start_x: float,
    yaw: float,
    pitch: float,
    power: float,
    spin: float,
    knuckle: bool = False,
    steps: int = 96,
) -> list[tuple[float, float, float]]:
    x, y, z = start_x, 0.11, 0.0
    vx = power * math.cos(pitch) * math.sin(yaw)
    vz = power * math.cos(pitch) * math.cos(yaw)
    vy = power * math.sin(pitch)
    pts: list[tuple[float, float, float]] = []
    dt = 1.0 / FPS
    wobble_t = 0.0
    wax = way = 0.0
    rng = random.Random(7)
    for _ in range(steps):
        speed = math.sqrt(vx * vx + vy * vy + vz * vz)
        if speed > 0.01:
            drag = DRAG * speed * dt
            vx *= 1.0 - drag
            vy *= 1.0 - drag
            vz *= 1.0 - drag
        if knuckle:
            wobble_t -= dt
            if wobble_t <= 0:
                wobble_t = rng.uniform(0.08, 0.16)
                wax = rng.uniform(-16, 16)
                way = rng.uniform(-11, 13)
            vx += wax * dt
            vy += way * dt
        else:
            vx += spin * MAGNUS * vz * dt
        vy -= GRAVITY * dt
        x += vx * dt
        y += vy * dt
        z += vz * dt
        if y < 0.11:
            y = 0.11
            pts.append((x, y, z))
            break
        pts.append((x, y, z))
        if z >= GOAL_Z + 1.2:
            break
    return pts


def load_font(size: int, bold: bool = False) -> pygame.font.Font:
    for name in ("yu gothic ui", "meiryo", "ms gothic", "malgun gothic"):
        font = pygame.font.SysFont(name, size, bold=bold)
        if font is not None:
            return font
    return pygame.font.Font(None, size)


def project(x: float, y: float, z: float) -> tuple[int, int, float]:
    t = clamp((z - CAM_NEAR_Z) / (CAM_FAR_Z - CAM_NEAR_Z), -0.08, 1.12)
    tp = t**0.82 if t >= 0 else t
    ground = CAM_NEAR_SY + (CAM_FAR_SY - CAM_NEAR_SY) * tp
    half_px = CAM_NEAR_HALF_PX + (CAM_FAR_HALF_PX - CAM_NEAR_HALF_PX) * tp
    ppm = half_px / CAM_WORLD_HALF
    sx = WIDTH * 0.5 + x * ppm
    sy = ground - y * ppm * 0.95
    return int(sx), int(sy), ppm


class Particle:
    def __init__(self, x: float, y: float, color: tuple[int, int, int], gravity: float = 280) -> None:
        self.x, self.y = x, y
        ang = random.uniform(0, math.tau)
        spd = random.uniform(40, 180)
        self.vx = math.cos(ang) * spd
        self.vy = math.sin(ang) * spd - 80
        self.life = random.uniform(0.35, 0.8)
        self.color = color
        self.r = random.randint(2, 5)
        self.gravity = gravity

    def update(self, dt: float) -> None:
        self.life -= dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += self.gravity * dt

    def draw(self, surface: pygame.Surface) -> None:
        if self.life <= 0:
            return
        pygame.draw.circle(surface, self.color, (int(self.x), int(self.y)), self.r)


class Ball:
    def __init__(self) -> None:
        self.reset(0.0)

    def reset(self, x: float) -> None:
        self.x, self.y, self.z = x, 0.11, 0.0
        self.vx = self.vy = self.vz = 0.0
        self.spin = 0.0
        self.spin_angle = 0.0
        self.spin_speed = 0.0
        self.alive = True
        self.rolling = False
        self.knuckle = False
        self.wobble_t = 0.0
        self.wobble_ax = 0.0
        self.wobble_ay = 0.0
        self.wobble_vis = 0.0
        self.curve_amount = 0.0

    def kick(self, yaw: float, pitch: float, power: float, spin: float, knuckle: bool, curve: float) -> None:
        cp, sp = math.cos(pitch), math.sin(pitch)
        self.vx = power * cp * math.sin(yaw)
        self.vz = power * cp * math.cos(yaw)
        self.vy = power * sp
        self.knuckle = knuckle
        self.curve_amount = curve
        if knuckle:
            self.spin = 0.0
            self.spin_speed = random.uniform(-1.2, 1.2)
        else:
            self.spin = spin
            # アウト=左回り(負)、イン=右回り(正)。カーブが強いほど速く回る
            self.spin_speed = -curve * 22.0
        self.rolling = False
        self.wobble_t = 0.0

    def update(self, dt: float) -> None:
        if not self.alive:
            return
        speed = math.sqrt(self.vx * self.vx + self.vy * self.vy + self.vz * self.vz)
        if speed > 0.01:
            drag = DRAG * speed * dt
            self.vx *= 1.0 - drag
            self.vy *= 1.0 - drag
            self.vz *= 1.0 - drag
        if self.knuckle:
            self.wobble_t -= dt
            if self.wobble_t <= 0:
                self.wobble_t = random.uniform(0.06, 0.14)
                self.wobble_ax = random.uniform(-22, 22)
                self.wobble_ay = random.uniform(-16, 18)
            self.vx += self.wobble_ax * dt
            self.vy += self.wobble_ay * dt
            self.wobble_vis += dt * 18
            self.spin_speed += random.uniform(-8, 8) * dt
            self.spin_speed = clamp(self.spin_speed, -3.5, 3.5)
        else:
            self.vx += self.spin * MAGNUS * self.vz * dt
            self.spin *= 1.0 - 0.12 * dt
        self.vy -= GRAVITY * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.z += self.vz * dt
        self.spin_angle += self.spin_speed * dt
        if self.y < 0.11:
            self.y = 0.11
            if abs(self.vy) > 1.2:
                self.vy = -self.vy * BOUNCE
                self.vx *= FRICTION
                self.vz *= FRICTION
                self.spin *= 0.55
                self.spin_speed *= 0.6
            else:
                self.vy = 0.0
                self.vx *= 0.92
                self.vz *= 0.92
                self.rolling = True
                self.knuckle = False
                if speed < 0.8:
                    self.vx = self.vz = self.spin = 0.0
                    self.spin_speed = 0.0
                    self.alive = False

    def draw(self, surface: pygame.Surface, preview_spin: float = 0.0) -> None:
        sx, sy, ppm = project(self.x, self.y, self.z)
        gx, gy, gppm = project(self.x, 0.0, self.z)
        sw = max(6, int(0.42 * gppm))
        sh = max(3, int(0.16 * gppm))
        pygame.draw.ellipse(surface, (18, 70, 28), (gx - sw // 2, gy - sh // 2, sw, sh))
        r = int(clamp(0.32 * ppm, 6, 12))
        jitter = 0
        if self.knuckle:
            jitter = int(math.sin(self.wobble_vis) * 2)
            pygame.draw.circle(surface, (170, 210, 255), (sx, sy), r + 3, 1)
        pygame.draw.circle(surface, WHITE, (sx + jitter, sy), r)
        pygame.draw.circle(surface, (30, 30, 32), (sx + jitter, sy), r, 1)
        angle = self.spin_angle if (abs(self.spin_speed) > 0.05 or abs(self.spin) > 0.05) else preview_spin
        spots = 6 if not self.knuckle else 5
        for i in range(spots):
            a = angle + i * math.tau / spots
            rad = r * (0.42 if i % 2 == 0 else 0.28)
            px = sx + jitter + int(math.cos(a) * rad)
            py = sy + int(math.sin(a) * rad)
            pygame.draw.circle(surface, (28, 28, 32), (px, py), max(1, r // 4))
        if abs(self.spin_speed) > 2.0 or abs(preview_spin) > 0.4:
            arc_r = r + 6
            start = angle
            pygame.draw.arc(
                surface,
                (80, 180, 255) if preview_spin <= 0 and self.spin_speed <= 0 else (255, 140, 90),
                (sx - arc_r, sy - arc_r, arc_r * 2, arc_r * 2),
                start,
                start + 1.8,
                2,
            )


class PlayerSprite:
    def __init__(
        self,
        x: float,
        z: float,
        shirt: tuple[int, int, int],
        shorts: tuple[int, int, int],
        height: float = 1.82,
    ) -> None:
        self.x, self.z = x, z
        self.y = 0.0
        self.shirt, self.shorts = shirt, shorts
        self.height = height
        self.dive_x = 0.0
        self.dive_y = 0.0

    def draw(self, surface: pygame.Surface, facing: int = 1) -> None:
        feet_x = self.x + self.dive_x
        jump = self.y + self.dive_y
        fx, fy, ppm = project(feet_x, jump, self.z)
        _, hy, _ = project(feet_x, jump + self.height, self.z)
        h = max(14, fy - hy)
        w = max(6, int(0.48 * ppm))
        body = pygame.Rect(fx - w // 2, fy - h, w, int(h * 0.55))
        legs = pygame.Rect(fx - w // 2 + 1, fy - int(h * 0.48), w - 2, int(h * 0.48))
        pygame.draw.ellipse(surface, SHADOW, (fx - w, fy - 3, w * 2, max(4, int(0.22 * ppm))))
        pygame.draw.rect(surface, self.shorts, legs, border_radius=3)
        pygame.draw.rect(surface, self.shirt, body, border_radius=4)
        hr = max(3, int(h * 0.12))
        pygame.draw.circle(surface, SKIN, (fx + facing, fy - h - hr // 2), hr)


class Goalkeeper:
    def __init__(self) -> None:
        self.height = 1.88
        self.prepare(0.0, "普通")

    def prepare(self, ball_x: float, difficulty: str) -> None:
        self.base_x = clamp(ball_x * 0.15, -1.4, 1.4)
        self.x = self.base_x
        self.z = GOAL_Z - 0.35
        self.com_y = 0.95
        self.vx = 0.0
        self.vy = 0.0
        self.skill, reaction = KEEPER_DIFFICULTIES[difficulty]
        self.react_in = random.uniform(*reaction)
        self.phase = "ready"
        self.body_angle = 0.0
        self.angle_vel = 0.0
        self.arm_ext = 0.25
        self.step_phase = 0.0
        self.plant_t = 0.0
        self.land_t = 0.0
        self.dust = 0.0
        self.target_x = self.base_x
        self.target_y = 1.0
        self.hand_x = self.x
        self.hand_y = 1.4

    def _launch(self, ball: Ball) -> None:
        t = clamp((GOAL_Z - ball.z) / max(0.4, ball.vz), 0.30, 0.95)
        pred_x = ball.x + ball.vx * t + 0.5 * ball.spin * MAGNUS * ball.vz * t * t
        pred_y = ball.y + ball.vy * t - 0.5 * GRAVITY * t * t
        miss = (1.0 - self.skill) * random.uniform(-1.1, 1.1)
        self.target_x = clamp(pred_x + miss, -GOAL_HALF_W + 0.1, GOAL_HALF_W - 0.1)
        self.target_y = clamp(pred_y + miss * 0.15, 0.45, GOAL_H - 0.1)
        dx = self.target_x - self.x
        self.vx = clamp(dx / t, -8.4, 8.4) * (0.72 + 0.28 * self.skill)
        desired = clamp(self.target_y - 0.15, 0.55, 1.85)
        self.vy = (desired - self.com_y + 0.5 * GRAVITY * t * t) / t
        self.vy = clamp(self.vy, 2.8, 9.2) * (0.78 + 0.22 * self.skill)
        self.angle_vel = clamp(dx * 0.85, -4.2, 4.2)
        self.phase = "flight"
        self.arm_ext = 0.35
        if ball.vz < 21:
            self.z = max(GOAL_Z - 1.35, self.z - 0.85)

    def update(self, dt: float, ball: Ball, active: bool) -> None:
        self.dust *= 0.90
        if not active:
            self.x += (self.base_x - self.x) * min(1.0, 4 * dt)
            self.com_y += (0.95 - self.com_y) * min(1.0, 8 * dt)
            self.body_angle *= 0.85
            self.phase = "ready"
            self.z = GOAL_Z - 0.35
            return

        if self.phase == "ready":
            self.phase = "step"

        if self.phase == "step":
            self.react_in -= dt
            self.step_phase += dt * 9.0
            flight_t = max(0.12, (GOAL_Z - ball.z) / max(0.2, ball.vz))
            pred_x = ball.x + ball.vx * flight_t
            step = (2.2 + 2.0 * self.skill) * dt
            self.x += clamp(pred_x * 0.42 - self.x, -step, step)
            self.com_y = 0.92 + 0.05 * math.sin(self.step_phase)
            if self.react_in <= 0:
                self.phase = "plant"
                self.plant_t = 0.07
                self.com_y = 0.78

        elif self.phase == "plant":
            self.plant_t -= dt
            self.com_y = 0.72
            if self.plant_t <= 0:
                self._launch(ball)

        elif self.phase == "flight":
            self.x += self.vx * dt
            self.com_y += self.vy * dt
            self.vy -= GRAVITY * dt
            self.body_angle = clamp(self.body_angle + self.angle_vel * dt, -1.35, 1.35)
            self.arm_ext = min(1.0, self.arm_ext + dt * 3.6)
            self.x = clamp(self.x, -GOAL_HALF_W - 0.4, GOAL_HALF_W + 0.4)
            belly = 0.20 + 0.12 * abs(math.sin(self.body_angle))
            if self.com_y <= belly and self.vy < 0:
                impact = -self.vy
                self.com_y = belly
                self.vy = -self.vy * 0.14 if impact > 4.0 else 0.0
                self.vx *= 0.48
                self.angle_vel *= 0.35
                self.phase = "land"
                self.land_t = 0.0
                self.dust = clamp(impact / 7.0, 0.2, 1.0)

        elif self.phase == "land":
            self.land_t += dt
            self.x += self.vx * dt
            self.com_y += self.vy * dt
            self.vy -= GRAVITY * dt
            self.vx *= 0.88
            self.angle_vel *= 0.82
            self.body_angle += self.angle_vel * dt
            if self.com_y < 0.32:
                self.com_y = 0.32
                self.vy = 0.0
                self.vx *= 0.7
            # 着地後は少し寝た姿勢から起き上がる
            if self.land_t > 0.35:
                self.body_angle += (0.0 - self.body_angle) * min(1.0, 2.2 * dt)
                self.com_y += (0.85 - self.com_y) * min(1.0, 2.0 * dt)

        direction = 1 if self.body_angle >= 0 else -1
        reach = 0.45 + 0.70 * self.arm_ext
        ca, sa = math.cos(self.body_angle), math.sin(self.body_angle)
        hx = direction * reach
        hy = 0.18
        self.hand_x = self.x + hx * ca - hy * sa
        self.hand_y = self.com_y + hx * sa + hy * ca

    def catches(self, ball: Ball) -> bool:
        if ball.z < self.z - 0.7 or ball.z > GOAL_Z + 0.3:
            return False
        dx = ball.x - self.hand_x
        dy = ball.y - self.hand_y
        reach = 0.62 + 0.28 * self.arm_ext
        if dx * dx + dy * dy * 0.55 < reach * reach:
            return True
        bx = ball.x - self.x
        by = ball.y - self.com_y
        return bx * bx + by * by * 0.5 < 0.55 * 0.55

    def draw(self, surface: pygame.Surface) -> None:
        fx, fy, ppm = project(self.x, 0.0, self.z)
        air = max(0.0, self.com_y - 0.32)
        shadow_w = max(10, int((0.7 + 0.9 * abs(math.sin(self.body_angle))) * ppm * (1.0 - air * 0.12)))
        pygame.draw.ellipse(
            surface,
            SHADOW,
            (fx - shadow_w // 2, fy - max(3, int(0.08 * ppm)), shadow_w, max(4, int(0.16 * ppm))),
        )
        if self.dust > 0.08:
            for i in range(-2, 3):
                ox = int(i * 7 * self.dust)
                pygame.draw.circle(surface, (90, 120, 70), (fx + ox, fy - 2), max(2, int(3 * self.dust)))

        def pt(lx: float, ly: float) -> tuple[int, int]:
            ca, sa = math.cos(self.body_angle), math.sin(self.body_angle)
            wx = self.x + lx * ca - ly * sa
            wy = self.com_y + lx * sa + ly * ca
            sx, sy, _ = project(wx, wy, self.z)
            return sx, sy

        direction = 1 if (self.target_x - self.base_x) >= 0 or self.body_angle > 0.05 else -1
        if abs(self.body_angle) < 0.08:
            direction = 1 if self.x >= self.base_x else -1
        ext = self.arm_ext
        hip = pt(0.0, -0.18)
        shoulder = pt(0.02 * direction, 0.32)
        head = pt(0.04 * direction, 0.58)
        near_hand = pt(direction * (0.42 + 0.55 * ext), 0.22 + 0.08 * ext)
        far_hand = pt(-direction * (0.28 + 0.12 * ext), 0.05)
        near_foot = pt(-direction * (0.12 + 0.35 * abs(self.body_angle)), -0.55)
        far_foot = pt(direction * 0.18, -0.50)
        knee = pt(-direction * 0.08, -0.36)

        torso_w = max(7, int(0.16 * ppm))
        limb = max(3, int(0.09 * ppm))
        pygame.draw.line(surface, GK_SHIRT, hip, shoulder, torso_w)
        pygame.draw.line(surface, GK_SHIRT, shoulder, near_hand, limb)
        pygame.draw.line(surface, GK_SHIRT, shoulder, far_hand, limb)
        pygame.draw.circle(surface, WHITE, near_hand, max(3, int(0.09 * ppm)))
        pygame.draw.circle(surface, WHITE, far_hand, max(3, int(0.08 * ppm)))
        pygame.draw.line(surface, GK_SHORTS, hip, knee, limb)
        pygame.draw.line(surface, GK_SHORTS, knee, near_foot, limb)
        pygame.draw.line(surface, GK_SHORTS, hip, far_foot, limb)
        pygame.draw.circle(surface, SKIN, head, max(4, int(0.13 * ppm)))
        pygame.draw.circle(surface, (40, 40, 50), (head[0], head[1] - 2), max(3, int(0.08 * ppm)), 1)


class Game:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("フリーキック")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.title_font = load_font(42, bold=True)
        self.font = load_font(28)
        self.small = load_font(20)
        self.tiny = load_font(16)
        self.ball = Ball()
        self.gk = Goalkeeper()
        self.kicker = PlayerSprite(1.15, -0.6, (40, 90, 210), (20, 40, 110))
        self.wall: list[PlayerSprite] = []
        self.particles: list[Particle] = []
        self.total_kicks = 8
        self.keeper_difficulty = "普通"
        self.reset_match()

    def reset_match(self) -> None:
        self.goals = 0
        self.kick_no = 1
        self.match_over = False
        self.reset_kick()

    def reset_kick(self) -> None:
        self.state = "aim"
        self.ball_start_x = random.uniform(-3.2, 3.2)
        self.ball.reset(self.ball_start_x)
        self.kicker.x = self.ball_start_x + 1.15
        self.aim_nx = clamp(-self.ball_start_x / GOAL_HALF_W * 0.25, -0.85, 0.85)
        self.aim_ny = 0.48
        self.curve = 0.0
        self.power = 0.0
        self.kick_gauge = 0.0
        self.charging = False
        self.charge_dir = 1.0
        self.result = ""
        self.result_timer = 0.0
        self.preview_spin = 0.0
        self.gk.prepare(self.ball_start_x, self.keeper_difficulty)
        self._build_wall()
        self.particles.clear()

    def _build_wall(self) -> None:
        side = -1.0 if self.ball_start_x >= 0 else 1.0
        n = random.choice((4, 5))
        gap = 0.55
        start = side * (0.4 + random.uniform(0.0, 0.8))
        self.wall = []
        for i in range(n):
            jumper = PlayerSprite(
                start + side * i * gap, WALL_Z, (200, 40, 50), (30, 30, 40), random.uniform(1.76, 1.9)
            )
            self.wall.append(jumper)

    def handle_events(self) -> bool:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False
                if event.key == pygame.K_r and self.match_over:
                    self.reset_match()
                if self.state == "aim" and event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    self.keeper_difficulty = {
                        pygame.K_1: "弱い",
                        pygame.K_2: "普通",
                        pygame.K_3: "強い",
                    }[event.key]
                    self.gk.prepare(self.ball_start_x, self.keeper_difficulty)
                if event.key in (pygame.K_SPACE, pygame.K_z):
                    self._on_kick_press()
            if event.type == pygame.KEYUP:
                if event.key in (pygame.K_SPACE, pygame.K_z):
                    self._on_kick_release()
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self._on_kick_press()
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self._on_kick_release()
        return True

    def _on_kick_press(self) -> None:
        if self.state == "aim":
            self.state = "power"
            self.charging = True
            self.power = 0.12
            self.charge_dir = 1.0
        elif self.state == "result" and not self.match_over:
            self.kick_no += 1
            if self.kick_no > self.total_kicks:
                self.match_over = True
            else:
                self.reset_kick()

    def _shot_angles(self) -> tuple[float, float]:
        tx = self.aim_nx * GOAL_HALF_W
        ty = self.aim_ny * GOAL_H
        dx = tx - self.ball.x
        dy = ty - 0.11
        dz = GOAL_Z
        yaw = math.atan2(dx, dz)
        pitch = math.atan2(dy, math.hypot(dx, dz))
        return yaw, pitch

    def _shot_spin(self) -> float:
        return self.curve * 12.0

    def _is_knuckle(self, gauge: float) -> bool:
        return abs(self.curve) < KNUCKLE_CURVE and gauge >= KNUCKLE_POWER

    def _on_kick_release(self) -> None:
        if self.state == "power" and self.charging:
            self.charging = False
            self.kick_gauge = self.power
            yaw, pitch = self._shot_angles()
            yaw, pitch, pwr = shot_from_gauge(yaw, pitch, self.power)
            knuckle = self._is_knuckle(self.power)
            self.ball.kick(yaw, pitch, pwr, self._shot_spin(), knuckle, self.curve)
            self.state = "flight"

    def update(self, dt: float) -> None:
        keys = pygame.key.get_pressed()
        if self.state in ("aim", "power"):
            mx, my = pygame.mouse.get_rel()
            if pygame.mouse.get_focused():
                self.aim_nx += mx * 0.0032
                self.aim_ny -= my * 0.0030
            speed = 1.15 * dt
            if keys[pygame.K_LEFT]:
                self.aim_nx -= speed
            if keys[pygame.K_RIGHT]:
                self.aim_nx += speed
            if keys[pygame.K_UP]:
                self.aim_ny += speed
            if keys[pygame.K_DOWN]:
                self.aim_ny -= speed
            if keys[pygame.K_a]:
                self.curve -= 1.8 * dt
            if keys[pygame.K_s]:
                self.curve += 1.8 * dt
            self.aim_nx = clamp(self.aim_nx, -1.18, 1.18)
            self.aim_ny = clamp(self.aim_ny, 0.08, 1.12)
            self.curve = clamp(self.curve, -1.0, 1.0)
            self.preview_spin += -self.curve * 16.0 * dt
            self.ball.spin_speed = -self.curve * 10.0
            self.ball.spin_angle = self.preview_spin

        if self.state == "power" and self.charging:
            self.power += self.charge_dir * dt * 0.92
            if self.power >= 1.0:
                self.power = 1.0
                self.charge_dir = -1.0
            elif self.power <= 0.08:
                self.power = 0.08
                self.charge_dir = 1.0

        self.gk.update(dt, self.ball, self.state in ("flight", "result"))

        if self.state == "flight":
            prev_z = self.ball.z
            self.ball.update(dt)
            self._check_wall(prev_z)
            self._check_goal(prev_z)
            if self.ball.z < -1.5 or abs(self.ball.x) > 18:
                self._set_result("外れ")
            elif self.ball.z > GOAL_Z + 4:
                self._set_result("オーバー" if self.kick_gauge >= SWEET_MAX else "外れ")
            elif not self.ball.alive and self.state == "flight":
                self._set_result("ショート" if self.ball.z < GOAL_Z - 0.3 else "外れ")

        if self.state == "result":
            self.result_timer += dt
            if self.ball.alive and not self.ball.rolling:
                self.ball.update(dt)
        for p in self.particles:
            p.update(dt)
        self.particles = [p for p in self.particles if p.life > 0]

        for man in self.wall:
            if self.state == "flight" and abs(self.ball.z - WALL_Z) < 4:
                man.y = min(0.45, man.y + dt * 1.6)
            else:
                man.y = max(0.0, man.y - dt * 1.2)

        if self.gk.dust > 0.35 and self.state in ("flight", "result"):
            gx, gy, _ = project(self.gk.x, 0.0, self.gk.z)
            if random.random() < 0.4:
                self.particles.append(Particle(gx, gy, (120, 150, 90), gravity=120))

    def _check_wall(self, prev_z: float) -> None:
        if not (prev_z <= WALL_Z <= self.ball.z or prev_z >= WALL_Z >= self.ball.z):
            return
        if self.ball.y > 2.05:
            return
        for man in self.wall:
            if abs(self.ball.x - man.x) < 0.42 and self.ball.y < man.height * 0.55 + man.y:
                self.ball.vz *= -0.35
                self.ball.vx += random.uniform(-3, 3)
                self.ball.vy *= 0.4
                self._set_result("壁に当たった")
                return

    def _check_goal(self, prev_z: float) -> None:
        if self.state != "flight":
            return
        if not (prev_z < GOAL_Z <= self.ball.z):
            return
        x, y = self.ball.x, self.ball.y
        if abs(abs(x) - GOAL_HALF_W) < POST_R + 0.12 and 0 <= y <= GOAL_H + 0.12:
            self.ball.vx *= -0.5
            self.ball.vz *= -0.2
            self._set_result("ポスト")
            return
        if y > GOAL_H + POST_R + 0.08:
            self._set_result("オーバー")
            return
        if abs(y - GOAL_H) < POST_R + 0.12 and abs(x) <= GOAL_HALF_W + 0.1:
            self.ball.vy *= -0.45
            self.ball.vz *= -0.2
            self._set_result("バー")
            return
        if abs(x) <= GOAL_HALF_W and 0.05 <= y <= GOAL_H:
            if self.gk.catches(self.ball):
                self.ball.vz *= -0.22
                self.ball.vx += (self.ball.x - self.gk.x) * 4
                self.ball.knuckle = False
                self._set_result("セーブ")
                return
            self._celebrate()
            tag = "ゴール！"
            if self.ball.knuckle:
                tag = "無回転ゴール！"
            self._set_result(tag)
            self.goals += 1
            return
        self._set_result("外れ")

    def _celebrate(self) -> None:
        gx, gy, _ = project(self.ball.x, self.ball.y, GOAL_Z)
        for _ in range(28):
            self.particles.append(Particle(gx, gy, random.choice(((255, 230, 80), WHITE, (255, 80, 80)))))

    def _set_result(self, text: str) -> None:
        if self.state != "flight":
            return
        self.state = "result"
        self.result = text
        self.result_timer = 0.0

    def draw_pitch(self) -> None:
        for i in range(HEIGHT):
            t = i / HEIGHT
            col = (
                int(SKY_TOP[0] + (SKY_BOT[0] - SKY_TOP[0]) * t),
                int(SKY_TOP[1] + (SKY_BOT[1] - SKY_TOP[1]) * t),
                int(SKY_TOP[2] + (SKY_BOT[2] - SKY_TOP[2]) * t),
            )
            pygame.draw.line(self.screen, col, (0, i), (WIDTH, i))
        pts = [
            project(-CAM_WORLD_HALF, 0, CAM_NEAR_Z),
            project(CAM_WORLD_HALF, 0, CAM_NEAR_Z),
            project(CAM_WORLD_HALF, 0, CAM_FAR_Z),
            project(-CAM_WORLD_HALF, 0, CAM_FAR_Z),
        ]
        pygame.draw.polygon(self.screen, PITCH, [(p[0], p[1]) for p in pts])
        for k in range(9):
            z0 = CAM_NEAR_Z + k * 3.0
            z1 = z0 + 1.5
            stripe = [
                project(-CAM_WORLD_HALF, 0, z0),
                project(CAM_WORLD_HALF, 0, z0),
                project(CAM_WORLD_HALF, 0, z1),
                project(-CAM_WORLD_HALF, 0, z1),
            ]
            pygame.draw.polygon(self.screen, PITCH_STRIPE, [(p[0], p[1]) for p in stripe])

        def line3(a: tuple[float, float, float], b: tuple[float, float, float]) -> None:
            pa, pb = project(*a), project(*b)
            pygame.draw.line(self.screen, (220, 235, 220), (pa[0], pa[1]), (pb[0], pb[1]), 2)

        line3((-GOAL_HALF_W - 0.1, 0, GOAL_Z), (GOAL_HALF_W + 0.1, 0, GOAL_Z))
        line3((-5.5, 0, GOAL_Z), (-5.5, 0, GOAL_Z - 5.5))
        line3((5.5, 0, GOAL_Z), (5.5, 0, GOAL_Z - 5.5))
        line3((-5.5, 0, GOAL_Z - 5.5), (5.5, 0, GOAL_Z - 5.5))
        line3((-9.15, 0, GOAL_Z), (-9.15, 0, GOAL_Z - 16.5))
        line3((9.15, 0, GOAL_Z), (9.15, 0, GOAL_Z - 16.5))
        line3((-9.15, 0, GOAL_Z - 16.5), (9.15, 0, GOAL_Z - 16.5))

    def draw_goal(self) -> None:
        posts = [
            (-GOAL_HALF_W, 0, GOAL_Z),
            (-GOAL_HALF_W, GOAL_H, GOAL_Z),
            (GOAL_HALF_W, GOAL_H, GOAL_Z),
            (GOAL_HALF_W, 0, GOAL_Z),
        ]
        pts = [project(*p) for p in posts]
        for i in range(3):
            pygame.draw.line(self.screen, WHITE, (pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1]), 3)
        net_back = [project(x, y, GOAL_Z + 1.6) for x, y, _ in posts]
        for a, b in zip(pts, net_back):
            pygame.draw.line(self.screen, (210, 220, 230), (a[0], a[1]), (b[0], b[1]), 1)
        pygame.draw.line(self.screen, (210, 220, 230), (net_back[1][0], net_back[1][1]), (net_back[2][0], net_back[2][1]), 1)

    def _current_shot(self) -> tuple[float, float, float, float, bool]:
        yaw, pitch = self._shot_angles()
        gauge = self.power if self.state == "power" else 0.55
        yaw, pitch, pwr = shot_from_gauge(yaw, pitch, gauge)
        knuckle = self._is_knuckle(gauge)
        spin = 0.0 if knuckle else self._shot_spin()
        return yaw, pitch, pwr, spin, knuckle

    def draw_aim(self) -> None:
        if self.state not in ("aim", "power"):
            return
        yaw, pitch, pwr, spin, knuckle = self._current_shot()
        path = predict_path(self.ball.x, yaw, pitch, pwr, spin, knuckle=False)
        if len(path) >= 2:
            pts = [project(px, py, pz)[:2] for px, py, pz in path[::2]]
            if len(pts) >= 2:
                pygame.draw.lines(self.screen, (255, 230, 90), False, pts, 5)
                pygame.draw.lines(self.screen, (255, 255, 230), False, pts, 2)
            impact = path[-1]
            ix, iy, _ = project(*impact)
            pygame.draw.circle(self.screen, (255, 80, 80), (ix, iy), 11, 3)
            pygame.draw.circle(self.screen, (255, 220, 80), (ix, iy), 4)

        ax = self.aim_nx * GOAL_HALF_W
        ay = self.aim_ny * GOAL_H
        sx, sy, ppm = project(ax, ay, GOAL_Z)
        r = max(14, int(0.55 * ppm))
        pygame.draw.circle(self.screen, (255, 240, 90), (sx, sy), r, 3)
        pygame.draw.line(self.screen, (255, 240, 90), (sx - r - 10, sy), (sx - 6, sy), 3)
        pygame.draw.line(self.screen, (255, 240, 90), (sx + 6, sy), (sx + r + 10, sy), 3)
        pygame.draw.line(self.screen, (255, 240, 90), (sx, sy - r - 10), (sx, sy - 6), 3)
        pygame.draw.line(self.screen, (255, 240, 90), (sx, sy + 6), (sx, sy + r + 10), 3)
        self.screen.blit(self.tiny.render("狙い", True, (255, 240, 90)), (sx + r + 8, sy - 10))

        if path:
            px, py, pz = path[-1]
            label = "着弾"
            if knuckle:
                label = "無回転・ブレ予測"
            lx, ly, _ = project(px, py, pz)
            self.screen.blit(self.tiny.render(label, True, (255, 120, 100)), (lx + 12, ly - 16))

        self._draw_goal_inset(path, knuckle)

    def _draw_goal_inset(self, path: list[tuple[float, float, float]], knuckle: bool) -> None:
        iw, ih = 300, 168
        box = pygame.Rect(WIDTH - iw - 16, 96, iw, ih)
        pygame.draw.rect(self.screen, (12, 28, 18), box, border_radius=8)
        pygame.draw.rect(self.screen, WHITE, box, 2, border_radius=8)
        inner = box.inflate(-36, -40)
        pygame.draw.rect(self.screen, (40, 130, 70), inner)
        pygame.draw.rect(self.screen, WHITE, inner, 3)
        title = "拡大：マウスの狙いと軌道"
        self.screen.blit(self.tiny.render(title, True, WHITE), (box.x + 10, box.y + 6))

        def goal_to_inset(nx: float, ny: float) -> tuple[int, int]:
            sx = inner.left + int((nx + 1.0) * 0.5 * inner.width)
            sy = inner.bottom - int(ny * inner.height)
            return clamp(sx, inner.left, inner.right), clamp(sy, inner.top, inner.bottom)

        aim = goal_to_inset(self.aim_nx, self.aim_ny)
        pygame.draw.circle(self.screen, (255, 240, 90), aim, 10, 2)
        pygame.draw.line(self.screen, (255, 240, 90), (aim[0] - 16, aim[1]), (aim[0] + 16, aim[1]), 2)
        pygame.draw.line(self.screen, (255, 240, 90), (aim[0], aim[1] - 16), (aim[0], aim[1] + 16), 2)

        if path:
            last = path[-1]
            nx = clamp(last[0] / GOAL_HALF_W, -1.4, 1.4)
            ny = clamp(last[1] / GOAL_H, -0.1, 1.4)
            hit = goal_to_inset(nx, ny)
            pygame.draw.circle(self.screen, (255, 70, 70), hit, 8)
            pygame.draw.line(self.screen, (255, 180, 80), aim, hit, 3)
            if knuckle:
                pygame.draw.circle(self.screen, (160, 210, 255), hit, 16, 1)
                pygame.draw.circle(self.screen, (160, 210, 255), (hit[0] + 6, hit[1] - 5), 16, 1)
        spin_txt = "無回転"
        if self.curve < -0.08:
            spin_txt = "イン 右回り"
        elif self.curve > 0.08:
            spin_txt = "アウト 左回り"
        self.screen.blit(self.tiny.render(spin_txt, True, (180, 220, 255)), (box.x + 10, box.bottom - 22))

    def draw_hud(self) -> None:
        hud = pygame.Surface((WIDTH, 86), pygame.SRCALPHA)
        hud.fill((8, 20, 12, 150))
        self.screen.blit(hud, (0, 0))
        title = self.title_font.render("フリーキック", True, WHITE)
        self.screen.blit(title, (24, 16))
        score = self.font.render(
            f"ゴール {self.goals} / {self.total_kicks}     キック {self.kick_no}/{self.total_kicks}",
            True,
            WHITE,
        )
        self.screen.blit(score, (320, 28))
        keeper_label = self.small.render(
            f"キーパー  1:弱い  2:普通  3:強い  [選択中: {self.keeper_difficulty}]",
            True,
            WHITE,
        )
        self.screen.blit(keeper_label, (24, 88))

        bar_x, bar_y, bar_w, bar_h = 24, HEIGHT - 54, 400, 18
        pygame.draw.rect(self.screen, (40, 70, 40), (bar_x, bar_y, int(bar_w * SWEET_MIN), bar_h), border_radius=6)
        pygame.draw.rect(
            self.screen,
            (40, 130, 70),
            (bar_x + int(bar_w * SWEET_MIN), bar_y, int(bar_w * (SWEET_MAX - SWEET_MIN)), bar_h),
        )
        pygame.draw.rect(
            self.screen,
            (140, 50, 40),
            (bar_x + int(bar_w * SWEET_MAX), bar_y, bar_w - int(bar_w * SWEET_MAX), bar_h),
            border_bottom_right_radius=6,
            border_top_right_radius=6,
        )
        fill = int(bar_w * self.power)
        if self.power < SWEET_MIN:
            col = (255, 210, 90)
        elif self.power <= SWEET_MAX:
            col = (90, 230, 130)
        else:
            col = (255, 90, 70)
        if fill > 0:
            pygame.draw.rect(self.screen, col, (bar_x, bar_y, fill, bar_h), border_radius=6)
        pygame.draw.rect(self.screen, WHITE, (bar_x, bar_y, bar_w, bar_h), 2, border_radius=6)
        self.screen.blit(self.small.render("強さ  黄:ショート  緑:最適  赤:オーバー / 無回転", True, WHITE), (bar_x, bar_y - 22))

        cx, cy, cw = 450, HEIGHT - 45, 160
        pygame.draw.rect(self.screen, (20, 40, 28), (cx, cy - 8, cw, 16), border_radius=8)
        knob = int(cx + cw * 0.5 + self.curve * cw * 0.45)
        pygame.draw.circle(self.screen, (120, 200, 255), (knob, cy), 9)
        if self.curve < -0.08:
            curve_name = "インカーブ A  右回り"
        elif self.curve > 0.08:
            curve_name = "アウトカーブ S  左回り"
        else:
            curve_name = "ストレート  A / S"
        self.screen.blit(self.small.render(curve_name, True, WHITE), (cx, cy - 30))

        hint = "ゴール上の大きな狙いをマウスで動かす"
        if self.state == "power":
            if self._is_knuckle(self.power):
                hint = "無回転シュート！左右・高さが不規則にブレる"
            else:
                hint = "緑で浮き玉が届く。赤はバー越え"
        elif self.state == "flight":
            hint = "無回転ブレ中..." if self.ball.knuckle else "ボール回転中..."
        elif self.state == "result":
            hint = "スペースで次のキック" if not self.match_over else "R でもう一度"
        self.screen.blit(self.small.render(hint, True, (230, 240, 230)), (640, HEIGHT - 50))

        if self.state == "result":
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 90))
            self.screen.blit(overlay, (0, 0))
            color = (255, 230, 80) if "ゴール" in self.result else (240, 240, 245)
            msg = self.title_font.render(self.result, True, color)
            self.screen.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 20)))
            if self.match_over:
                end = self.font.render(f"終了  {self.goals} ゴール！  R でリスタート", True, WHITE)
                self.screen.blit(end, end.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 28)))

    def draw(self) -> None:
        self.draw_pitch()
        self.draw_goal()
        self.gk.draw(self.screen)
        for man in sorted(self.wall, key=lambda m: m.z, reverse=True):
            man.draw(self.screen)
        self.draw_aim()
        self.ball.draw(self.screen, preview_spin=self.preview_spin)
        self.kicker.draw(self.screen, facing=-1)
        for p in self.particles:
            p.draw(self.screen)
        self.draw_hud()
        pygame.display.flip()

    def run(self) -> None:
        pygame.mouse.get_rel()
        running = True
        while running:
            dt = self.clock.tick(FPS) / 1000.0
            running = self.handle_events()
            self.update(dt)
            self.draw()
        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    Game().run()
