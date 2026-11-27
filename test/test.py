# SPDX-FileCopyrightText: © 2026 Leonardo Rama
# SPDX-License-Identifier: Apache-2.0
#
# Tests for the 6-element space-time sigma-delta.
# Every output bit of the chip is compared with a Python reference model
# (sd_model.py) that implements the same equations.

import random
import numpy as np
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge

from sd_model import step, N


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 50, unit="ns").start())   # 20 MHz
    dut.ena.value = 1
    dut.ui_in.value = 128
    dut.uio_in.value = 0
    await reset(dut, 5)


async def reset(dut, cycles):
    """Reset for some clock cycles. All inputs change at the FALLING clock edge
    (middle of the cycle), so the test also works in the gate-level simulation,
    where the clock reaches the flip-flops a few ns late (clock-tree buffers)."""
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def drive(dut, xs, modes):
    """Apply x[k] and mode[k] at a falling edge, before rising clock edge k;
    read the outputs at the next falling edge (half a cycle after edge k)."""
    outs = []
    for x, m in zip(xs, modes):
        dut.ui_in.value = int(x)
        dut.uio_in.value = int(m)
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        outs.append([(int(dut.uo_out.value) >> n) & 1 for n in range(N)])
    return np.array(outs)


def model(xs, modes):
    """Same sequence through the reference model (inputs are registered,
    so the chip uses the value applied one edge earlier; reset value 128)."""
    xr = [128] + list(xs[:-1])
    mr = [0] + list(modes[:-1])
    E = [0] * N
    out = []
    for x, m in zip(xr, mr):
        y, E = step([x - 128] * N, E, m)
        out.append(y)
    return np.array(out)


@cocotb.test()
async def test_constant_inputs(dut):
    """Constant x, both modes: bit-exact against the model, and correct mean."""
    await start(dut)
    for mode in (0, 1):
        for x in (0, 1, 64, 100, 128, 200, 255):
            xs = [x] * 600
            # restart from reset so the model and the chip start from the same state
            await reset(dut, 2)
            chip = await drive(dut, xs, [mode] * 600)
            ref = model(xs, [mode] * 600)
            assert (chip == ref).all(), f"mismatch mode={mode} x={x}"
            mean = chip[100:].mean(0) * 256          # fraction of ones * 256
            assert np.all(np.abs(mean - x) < 2), f"mean wrong: {mean}"
            dut._log.info(f"mode={mode} x={x:3d} ok, mean per element = {np.round(mean,1)}")


@cocotb.test()
async def test_random_inputs(dut):
    """x changes every cycle, mode toggles: bit-exact against the model."""
    await start(dut)
    random.seed(1)
    xs = [random.randrange(256) for _ in range(3000)]
    modes = [(k // 500) % 2 for k in range(3000)]
    chip = await drive(dut, xs, modes)
    ref = model(xs, modes)
    assert (chip == ref).all(), "mismatch with random inputs"
    dut._log.info(f"3000 random cycles: all {N} outputs identical to the model")


# ---------------------------------------------------------------------------
# Extra tests (checks taken from the notebook, run on the chip's outputs)
# ---------------------------------------------------------------------------

def random_band_limited(T, B, seed, rms=40):
    """8-bit samples of a random signal limited to the band |f| < B (fixed seed)."""
    rng = np.random.default_rng(seed)
    X = np.fft.fft(rng.standard_normal(T + 1))
    X[np.abs(np.fft.fftfreq(T + 1)) >= B] = 0
    z = np.real(np.fft.ifft(X))
    return np.clip(np.round(128 + rms * z / z.std()), 0, 255).astype(int)


def nearest_prime(n):
    is_prime = lambda m: m > 1 and all(m % p for p in range(2, int(m**0.5) + 1))
    for d in range(n):
        for c in (n - d, n + d):
            if is_prime(c):
                return c


def tone_input(osr, frac, T, amplitude=96):
    """Sine with k periods in the T-sample record. k is a prime number, so it has
    no common factor with T (standard ADC-testing rule, IEEE 1241): the input
    never repeats inside the record, and the measured SNDR is meaningful."""
    B = 1 / (2 * osr)
    k = nearest_prime(max(3, int(round(T * B * frac))))
    t = np.arange(T + 1)
    x = np.clip(np.round(128 + amplitude * np.sin(2 * np.pi * k / T * t)), 0, 255).astype(int)
    return x, k, B


def in_band(sig, B):
    S = np.fft.fft(sig) / len(sig)
    f = np.fft.fftfreq(len(sig))
    return np.sum(np.abs(S[np.abs(f) < B]) ** 2)


async def run_from_reset(dut, xs, mode):
    await reset(dut, 2)
    chip = await drive(dut, xs, [mode] * len(xs))
    assert (chip == model(xs, [mode] * len(xs))).all(), "chip differs from model"
    return chip


@cocotb.test()
async def test_extreme_inputs(dut):
    """Worst cases for the internal number widths: full-scale steps and long
    full-scale constant inputs. An overflow inside the chip would make it
    differ from the model (which uses unlimited integers)."""
    await start(dut)
    patterns = {
        "alternating 0/255": [0, 255] * 1000,
        "square wave 0/255, period 64": ([0] * 32 + [255] * 32) * 30,
        "constant 0 then 255": [0] * 1000 + [255] * 1000,
    }
    for mode in (0, 1):
        for name, xs in patterns.items():
            await run_from_reset(dut, xs, mode)
            dut._log.info(f"mode={mode} {name}: identical to the model")


def sndr(signal, k, B):
    """Standard SNDR (as in IEEE 1241 / ADC testing) for a sine at FFT bin k with
    coherent sampling (an integer number of periods in the record, no window):
    signal = power in bins +-k, noise + distortion = all other bins inside the
    band except DC."""
    T = len(signal)
    S = np.abs(np.fft.fft(signal) / T) ** 2
    f = np.fft.fftfreq(T)
    sig = np.zeros(T, bool); sig[[k, T - k]] = True
    other = (np.abs(f) < B) & ~sig
    other[0] = False
    return 10 * np.log10(S[sig].sum() / S[other].sum())


TONE_FRACTIONS = (0.2, 0.3, 0.4, 0.5, 0.6)      # sine frequency / band edge


@cocotb.test()
async def test_beam_snr(dut):
    """Standard SNDR of the signal radiated at broadside (sum of the N outputs),
    sine input, OSR 32, averaged over 5 sine frequencies, MODE 0 versus MODE 1.
    Expected average gain of MODE 1 (from the model, prime k): about +8 dB (8 el.),
    +6.5 dB (6 el.), +4 dB (4 el.)."""
    await start(dut)
    T, OSR = 8192, 32
    res = {0: [], 1: []}
    for frac in TONE_FRACTIONS:
        xs, k, B = tone_input(OSR, frac, T)
        for mode in (0, 1):
            chip = (await run_from_reset(dut, xs, mode))[1:]
            res[mode].append(sndr((2.0 * chip - 1).sum(axis=1), k, B))
        dut._log.info(f"sine at {frac:.1f} B: MODE 0 = {res[0][-1]:.1f} dB, MODE 1 = {res[1][-1]:.1f} dB, "
                      f"gain {res[1][-1] - res[0][-1]:+.1f} dB")
    gain = float(np.mean(res[1]) - np.mean(res[0]))
    dut._log.info(f"average: MODE 0 = {np.mean(res[0]):.1f} dB, MODE 1 = {np.mean(res[1]):.1f} dB, gain {gain:+.1f} dB")
    required = {8: 5.0, 6: 4.0, 4: 1.5}[N]
    assert gain > required, f"gain {gain:.1f} dB below {required} dB"


@cocotb.test()
async def test_single_element_snr(dut):
    """One element in MODE 0 is a plain first-order sigma-delta. Its standard SNDR
    (sine, OSR 32, amplitude 96/128, average of 5 frequencies) must agree with
    the thesis Eq. 2.5: 2.61 + 30 log10(OSR) + 20 log10(96/128) = 45.3 dB."""
    await start(dut)
    T, OSR = 8192, 32
    theory = 2.61 + 30 * np.log10(OSR) + 20 * np.log10(96 / 128)
    vals = []
    for frac in TONE_FRACTIONS:
        xs, k, B = tone_input(OSR, frac, T)
        chip = (await run_from_reset(dut, xs, 0))[1:]
        vals.append(sndr(2.0 * chip[:, 0] - 1, k, B))
    snr = float(np.mean(vals))
    dut._log.info(f"single element: {snr:.1f} dB (range {min(vals):.1f} to {max(vals):.1f}), Eq. 2.5 {theory:.1f} dB")
    assert abs(snr - theory) < 2.0


@cocotb.test()
async def test_noise_direction(dut):
    """In-band noise + distortion radiated in each direction (lambda/2 spacing,
    beam at 0 deg), relative to the signal at 0 deg. Sine input, OSR 32, average
    of 5 frequencies. Expected: MODE 1 lower at 0 deg, higher at 90 deg (the
    noise is moved, not removed)."""
    await start(dut)
    T, OSR = 8192, 32
    angles = (0, 30, 60, 90)
    acc = {(m, a): [] for m in (0, 1) for a in angles}
    for frac in TONE_FRACTIONS:
        xs, k, B = tone_input(OSR, frac, T)
        f = np.fft.fftfreq(T)
        sig = np.zeros(T, bool); sig[[k, T - k]] = True
        other = (np.abs(f) < B) & ~sig
        other[0] = False
        for mode in (0, 1):
            s = 2.0 * (await run_from_reset(dut, xs, mode))[1:] - 1
            S0 = np.abs(np.fft.fft(s.sum(axis=1)) / T) ** 2
            P_signal_0 = S0[sig].sum()
            for angle in angles:
                w = np.exp(-1j * np.pi * np.sin(np.radians(angle)) * np.arange(N))
                Sa = np.abs(np.fft.fft((s * w).sum(axis=1)) / T) ** 2
                acc[(mode, angle)].append(Sa[other].sum() / P_signal_0)
    noise = {key: 10 * np.log10(np.mean(v) + 1e-40) for key, v in acc.items()}
    fmt = lambda v: "exact null (identical outputs cancel)" if v < -200 else f"{v:6.1f} dB"
    for angle in angles:
        dut._log.info(f"angle {angle:2d} deg: noise/signal MODE 0 = {fmt(noise[(0, angle)])}, "
                      f"MODE 1 = {fmt(noise[(1, angle)])}")
    assert noise[(1, 0)] < noise[(0, 0)] - 1
    assert noise[(1, 90)] > noise[(0, 90)]
