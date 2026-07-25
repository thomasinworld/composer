# The mathematics of combining two tracks

The question "is there a proper mathematical way to mix two songs into
something new?" has a real answer: yes, and it is a well-posed signal
processing problem with a standard solution. This is what `mix_tracks`
implements, step by step, with the reasoning for each.

## Why summing doesn't work

The naive operation is
```
y[n] = a·x₁[n] + b·x₂[n]
```
This is correct only if the two signals are already on the same time grid, in
compatible harmony, and spectrally out of each other's way. Two independently
generated songs satisfy none of those. Three things go wrong, in order of
severity:

**1. Time.** Track A at 120 BPM and track B at 126 BPM diverge by 5% — one beat
in twenty. After eight bars they are half a beat apart, which reads as sloppy,
then as two different songs playing at once.

**2. Harmony.** Two keys a tritone apart share almost no pitch classes. The sum
is not "richer", it is dissonant in a way no gain change fixes.

**3. Phase and spectrum.** Where both tracks have energy in the same band,
their sum depends on relative phase. Correlated content adds up to +6 dB where
in phase and cancels toward −∞ dB where out of phase — this is why a
badly-made mash-up sounds simultaneously loud and hollow. For uncorrelated
content the powers add: summing N sources of equal power raises level by
`10·log10(N)` dB (≈3 dB for two), whereas summing N *identical* sources raises
it by `20·log10(N)` dB (6 dB for two). Knowing which regime you're in is what
gain staging is.

Fixing all three, in order, is the whole job.

## 1. Tempo estimation

You cannot align to a grid you haven't measured.

**Onset envelope.** Music's rhythmic information lives in sudden energy
increases. Split the signal into bands with a biquad filterbank, take
short-time RMS per band, and half-wave rectify the log difference:

```
flux[t] = Σ_bands max(0, log E_b[t] − log E_b[t−1])
```

The log matters: it makes the detector scale-invariant, so a quiet hi-hat
registers like a loud one. Two practical traps, both of which mixdesk hit
during development:

- The measurement window must span several cycles of the lowest band. With an
  11 ms window, a 60 Hz kick makes per-frame RMS oscillate at its own cycle
  rate and *every second frame* looks like an onset. mixdesk uses a 46 ms
  window at an 11.6 ms hop.
- Seeding `E[−1] = 0` produces a log difference of ~9 at the first frame — an
  order of magnitude bigger than any real onset. That single spike dominates
  the autocorrelation below and makes every track detect as the same tempo.

Then **peak-pick**: keep local maxima above `mean + 0.6σ` and zero everything
else. A sparse spike train autocorrelates to one unambiguous period; a dense
envelope gives a dozen near-equal candidates.

**Period.** Autocorrelate the envelope:
```
r[τ] = (1/(N−τ)) Σₙ flux[n]·flux[n+τ]
```
Dividing by the number of overlapping terms, not by N, matters: the biased
estimator decays with τ and tilts every answer fast. Search τ over 60–200 BPM.

**The octave problem.** A pulse train correlates just as well at 2τ as at τ, so
60, 120, and 240 BPM are all defensible for the same audio. Two mitigations:
a log-normal prior centred on 120 BPM (listeners resolve ambiguity toward a
moderate tempo), and an explicit check of whether the half or double period
scores materially better.

## 2. Beat phase

Knowing the period isn't knowing where beat one is. Correlate the envelope
against a pulse train at the detected period, sweeping the phase, and take the
argmax:
```
offset = argmax_φ Σₖ flux[φ + k·period]
```
This matters because layers must be trimmed to their *own* beat one before
anything else. Two tracks at identical tempo but a quarter-beat apart sound
worse than two tracks at different tempos.

## 3. Key estimation

**Chroma.** Fold the magnitude spectrum onto 12 pitch classes by mapping each
bin's frequency to its nearest semitone:
```
pitch_class(f) = (round(12·log₂(f/440)) + 9) mod 12
```
The `+9` is not decoration: A440 is 0 semitones from itself, but A is index 9
of a scale that starts at C. Omitting it rotates every key by three semitones —
which is silent, plausible-looking, and poisons every transposition downstream.
mixdesk shipped that bug for exactly one test run.

**Key.** Correlate the 12-vector against the Krumhansl-Kessler major and minor
tonal-hierarchy profiles at all 12 rotations; the best of the 24 wins. Use the
margin over the runner-up as confidence.

Note that the loudest pitch class is frequently the *fifth*, not the tonic.
That's precisely why key-finding correlates against a profile rather than
taking an argmax.

## 4. Harmonic compatibility

Two keys are compatible when they share most of their pitch classes. The
circle of fifths encodes this: adjacent positions differ by one accidental.
Position on the circle is
```
position(tonic) = (tonic · 7) mod 12
```
and a minor key sits at the same position as its relative major (A minor and C
major have identical notes), so
```
position(tonic, minor) = position((tonic + 3) mod 12, major)
```
Distance is the circular distance between positions, 0 to 6. This is exactly
what DJ "Camelot wheel" notation encodes — it's the circle of fifths with the
positions renumbered.

- **0–1 step**: layer freely.
- **2 steps**: usually fine, some tension.
- **3+ steps**: transpose one track, or accept the dissonance deliberately.

To transpose, take the *shortest signed* interval, wrapped into −6…+6
semitones: going up 9 and down 3 reach the same key, and down 3 does less
damage.

## 5. Time-stretching without changing pitch

Resampling changes tempo and pitch together. To change only tempo you need
either a phase vocoder (STFT, scale the phase advance, resynthesise) or
**WSOLA** — waveform-similarity overlap-add, which mixdesk uses because it
preserves transients better and needs no FFT.

WSOLA places windowed frames on a fixed synthesis grid `k·Hₛ`, reading from a
fixed analysis grid `k·Hₐ` where `Hₐ = Hₛ/α`. The overlap-add would tear the
waveform at each join, so before placing frame k you search ±10 ms around the
analysis position for the segment most similar to the *natural continuation* of
the frame you just placed — the previous frame advanced by `Hₛ`:
```
best = argmax_δ Σᵢ x[read + δ + i] · x[prev + Hₛ + i]
```
Then Hann-window and overlap-add with normalisation by the summed window.

The subtlety that breaks naive implementations: both grids must stay **fixed**.
If you advance the analysis pointer from the search result (`read = best + Hₐ`)
the drift compounds, the search starts always selecting `prev + Hₛ` — a perfect
self-match — and the output comes out at the *input* length. No error, no
warning, just no stretch. mixdesk's test asserts the output length ratio for
exactly this reason.

Practical limit: beyond about ±25%, WSOLA smears transients audibly. Halving or
doubling the source tempo usually brings the required ratio back inside the
window, which is why mixdesk tries `α`, `2α`, and `α/2` and takes whichever
lands in 0.75–1.34.

## 6. Transposition

Pitch-shift by n semitones = resample by `r = 2^(n/12)`, which changes duration
by `1/r`, then time-stretch by `r` to put the duration back:
```
transpose(x, n) = WSOLA(resample(x, r), r),  r = 2^(n/12)
```
Two costs worth knowing: formants shift with the pitch, so voices start
sounding synthetic beyond about ±3 semitones; and every stretch/shift pass
compounds artefacts, so do it once from the original rather than iteratively.

## 7. Spectral room

Once the layers are on a grid, the remaining problem is that two sources
competing in one band produce mud. Three tools, in increasing sophistication:

**Complementary filtering.** Give each band an owner. A high-pass at 300 Hz on
the pad hands the low end to the bass outright. Crude, and by far the most
effective single move available.

**Sidechain ducking.** Attenuate layer B in proportion to layer A's
instantaneous level. This is the time-domain, full-band special case of:

**Time-frequency masking.** For each STFT bin, split the available energy
between sources by their relative magnitude:
```
mask_i(t,f) = |X_i(t,f)|^p / Σⱼ |X_j(t,f)|^p
```
With `p = 2` this is a Wiener filter — the minimum-mean-square-error estimator
for separating sources. It is worth noticing that this is *the same equation*
source-separation models use to pull stems apart; running it forward instead of
backward is a mixer that gives every source only the time-frequency space no
one else is using. mixdesk currently ships the first two; masking is the
natural next addition.

## 8. Gain staging and loudness

Perceived loudness is not peak amplitude and not RMS. The standard is
**ITU-R BS.1770**: filter each channel with a K-weighting curve (a +4 dB
high-shelf around 1.7 kHz for head-related boost, plus a 38 Hz high-pass, both
as biquads), take mean square per channel, sum with channel weights, and
convert:
```
L = −0.691 + 10·log₁₀(Σᵢ Gᵢ · zᵢ)   LUFS
```
Then gate: measure 400 ms blocks at 75% overlap, drop blocks below −70 LUFS
absolute, compute the mean of what's left, and drop blocks more than 10 LU
below *that*. The gating is what stops silence between sections from dragging
the reading down.

Targets: −14 LUFS for streaming, −9 for club-loud, −23 for broadcast.

## 9. Limiting

After normalising to a target LUFS, peaks may exceed full scale. Clipping adds
harmonics; limiting trades transparency instead.

The required gain per sample is `min(1, ceiling/peak[n])`. A one-pole smoother
on that is *not* enough — it lags the peak it's reacting to and overshoots the
ceiling. You need **look-ahead**: take a sliding minimum of the required gain
over the next few milliseconds, so reduction is already in place before the
transient arrives, then let a one-pole release bring the gain back up, clamped
to the windowed minimum at every sample. That clamp is what makes the ceiling a
guarantee rather than an aspiration.

One more subtlety: a sample-domain limiter bounds sample peaks, but the
reconstructed analog waveform can peak *between* samples. Estimate true peak by
interpolating 4× and trim whatever is left statically. Hence a −1 dBTP default
ceiling rather than 0.

## 10. Crossfades

Two curves, and the choice is not aesthetic:

- **Equal power** (`gain_a = cos(πt/2)`, `gain_b = sin(πt/2)`): `a² + b² = 1`.
  Correct for *uncorrelated* material, where powers add. A linear fade between
  two different songs dips ~3 dB in the middle.
- **Equal gain** (`a = 1−t`, `b = t`): `a + b = 1`. Correct for *correlated*
  material — two takes of the same song, or a loop splicing to itself — where
  amplitudes add and equal-power would bulge ~3 dB hot in the middle.

Snap the fade to a downbeat. A perfectly executed crossfade starting an eighth
off the grid sounds like a mistake.

## Putting it together

```
for each layer:
    analyse            → bpm, beat offset, key, LUFS
choose target grid     → anchor track's tempo and key, or explicit
for each layer:
    trim to beat one
    WSOLA stretch      → target_bpm / detected_bpm  (try ×2, ÷2)
    transpose          → shortest signed semitone delta
    filter             → hand each band an owner
    gain               → supporting layers 4-8 dB down
    pan                → constant power, cos/sin
sum
normalise              → BS.1770 gated LUFS to target
limit                  → look-ahead, true-peak ceiling
```

Every step is measurable, every step has a defensible default, and every step
has a failure mode you can name. That's what makes it engineering rather than
guesswork — and it's why the most useful thing you can do is generate the
source material at a common tempo and key in the first place, so most of this
chain becomes a no-op.
