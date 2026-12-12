"""Urmărirea artistului în cadru: filtru Kalman cu viteză constantă + netezire RTS (Rauch-Tung-Striebel).
Modelul e liniar (măsurăm direct poziția feței), deci EKF-ul ar da exact același rezultat ca filtrul Kalman clasic.
Offline: avem tot clipul, așa că netezirea înapoi elimină întârzierea pe care ar avea-o un filtru în timp real."""
import numpy as np

Q_ACCEL = 0.2  # cât de brusc se poate mișca fața (lățimi de cadru / s²); mai mic = crop mai calm
R_MEAS = 0.03  # zgomotul detectorului de fețe (fracțiune din lățime, 1σ)
GATE = 3.0  # σ: o față mai departe de atât de predicție = altă persoană sau detecție greșită, se ignoră
HUBER = 1.5  # σ: peste atât, măsurătoarea contează tot mai puțin (detecții dubioase din interiorul porții)
DEADZONE = 0.035  # cât se poate mișca fața (fracțiune din lățime) până să urnim crop-ul; ~11% din lățimea crop-ului 9:16
EASE = 5  # eșantioane: netezirea pornirilor și opririlor de panoramare (la 4 fps, ~1.25 s)


def smooth_track(times, candidates, x0):
    """times: [t]; candidates: pentru fiecare t, lista pozițiilor x (0..1) ale fețelor detectate (poate fi goală);
    x0: poziția de start. Returnează x netezit (0..1) pentru fiecare t."""
    n = len(times)
    H_R = R_MEAS**2
    x, P = np.array([x0, 0.0]), np.diag([0.05**2, 0.2**2])
    post_x, post_P, prior_x, prior_P, Fs = [], [], [], [], []
    for i in range(n):
        dt = times[i] - times[i - 1] if i else 0.0
        F = np.array([[1.0, dt], [0.0, 1.0]])
        G = np.array([dt**2 / 2, dt])  # zgomot de accelerație (model discret cu accelerație albă)
        x, P = F @ x, F @ P @ F.T + Q_ACCEL**2 * np.outer(G, G)
        prior_x.append(x), prior_P.append(P), Fs.append(F)
        S = P[0, 0] + H_R
        gated = [z for z in candidates[i] if (z - x[0]) ** 2 <= GATE**2 * S]
        if gated:  # asociere: fața cea mai apropiată de unde ne așteptăm să fie artistul
            z = min(gated, key=lambda z: abs(z - x[0]))
            # Huber: inovațiile mari primesc zgomot mai mare, deci trag mai puțin de traiectorie
            w = max(1.0, abs(z - x[0]) / (HUBER * np.sqrt(S)))
            S = P[0, 0] + H_R * w
            K = P[:, 0] / S
            x = x + K * (z - x[0])
            P = P - np.outer(K, P[0, :])
        post_x.append(x), post_P.append(P)
    xs = np.array(post_x)
    Ps = np.array(post_P)
    for i in range(n - 2, -1, -1):  # RTS: netezire înapoi folosind și măsurătorile de după
        C = Ps[i] @ Fs[i + 1].T @ np.linalg.inv(prior_P[i + 1])
        xs[i] = xs[i] + C @ (xs[i + 1] - prior_x[i + 1])
        Ps[i] = Ps[i] + C @ (Ps[i + 1] - prior_P[i + 1]) @ C.T
    return np.clip(xs[:, 0], 0.0, 1.0)


def camera_path(xs, deadzone=DEADZONE, ease=EASE):
    """Ca un operator: crop-ul stă pe loc cât fața rămâne în zona moartă și o urmează doar când iese din ea,
    apoi pornirile și opririle sunt îndulcite. xs: poziția netezită a feței (0..1) pe eșantioane."""
    cam = np.empty(len(xs))
    c = xs[0]
    for i, x in enumerate(xs):
        c = min(max(c, x - deadzone), x + deadzone)
        cam[i] = c
    if len(cam) > 2 and ease > 1:
        k = np.bartlett(ease + 2)[1:-1]
        cam = np.convolve(np.pad(cam, ease // 2, mode="edge"), k / k.sum(), mode="valid")[: len(xs)]
    return np.clip(cam, 0.0, 1.0)
