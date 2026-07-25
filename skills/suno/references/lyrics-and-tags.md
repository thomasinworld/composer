# Lyrics and meta-tags

The `lyrics` parameter carries two jobs: the words, and the arrangement. The
structure tags are the arrangement.

## Structure tags

Recognized and respected:

`[Intro]` `[Verse]` `[Verse 1]` `[Pre-Chorus]` `[Chorus]` `[Post-Chorus]`
`[Bridge]` `[Breakdown]` `[Drop]` `[Instrumental]` `[Guitar Solo]`
`[Refrain]` `[Interlude]` `[Outro]` `[Fade Out]`

Formatting rules that matter:

- One tag per line, on its own line.
- Blank line between every section. Suno reads the whitespace as a boundary.
- Repeat `[Chorus]` verbatim each time you want the same chorus. Writing
  "chorus x2" gets sung literally.
- Sections you leave out get invented. If you don't want a bridge, don't leave
  a gap where one obviously goes — end on `[Chorus]` `[Outro]`.

## Performance and production tags

Inline, on their own line inside a section:

Delivery: `[whispered]` `[belted]` `[spoken]` `[falsetto]` `[shouted]`
`[double-time]` `[a cappella]` `[harmonized]`
Arrangement: `[drums drop out]` `[full band enters]` `[strings swell]`
`[bass only]` `[half-time]` `[key change]` `[build]` `[silence]`
Voice: `[female vocal]` `[male vocal]` `[duet]` `[choir]` `[gang vocals]`

These are suggestions, not commands — expect roughly 70% compliance. The ones
that work most reliably are the subtractive ones (`[drums drop out]`,
`[bass only]`); additive ones are hit-or-miss.

Never use parenthetical stage directions like `(guitar solo here)` — they get
sung.

## Section engineering

**Verse.** Concrete images, one scene. Eight to twelve syllables per line for
ballads, four to six for fast genres. Four lines is the safe default; six
starts crowding the chorus.

**Pre-chorus.** Two lines, shorter than the verse lines, rising. This is what
makes a chorus feel like it arrives rather than just happens.

**Chorus.** The title line first or last. Shorter lines than the verse —
contrast in line length is what Suno converts into a lift. Repeat the hook;
one repeat inside the chorus is standard, two is an earworm.

**Bridge.** Change something: perspective (I → you), tense, or harmony. Four
lines maximum. This is the most common place for a render to fall apart, so
keep it short.

**Outro.** Two lines or an `[Instrumental]` tag. Open-ended outros tend to
ramble; give it somewhere to stop.

## Writing that survives generation

- **Concrete beats abstract.** "Your coat still on the second hook" lands;
  "the memory of you lingers" evaporates.
- **Sing-ability.** Read it aloud at tempo. Consonant clusters (`strengths`,
  `twelfths`) come out mangled.
- **Rhyme loosely.** Perfect rhyme makes Suno's phrasing predictable and
  nursery-ish. Slant rhyme sounds more like a record.
- **Repetition is structure.** Repeating a line is the cheapest way to make a
  section feel intentional.
- **Watch the character budget.** 5000 on V4_5+, 3000 on V3_5/V4. A full song
  is usually 1200–2000, so the ceiling rarely binds — but a lyric sheet with
  every chorus written out three times can hit it on the old models.

## Instrumentals

Omit `lyrics` entirely (or set `instrumental: true`). You can still shape the
arrangement through `style` — `slow build, sparse first minute, full
arrangement from the halfway point` is understood.

For instrumentals with vocal *texture* but no words, ask for it in the style
field: `wordless vocal pad`, `chopped vocal samples`, `choir as texture`.

## Moderation

`SENSITIVE_WORD_ERROR` means Suno's filter rejected the submission. Usual
causes, in order of frequency:

1. A named artist in `style` or `title`.
2. Explicit lyrics — slurs, graphic violence, drug branding.
3. Real public figures named in the lyrics.

Rephrase rather than retry. Describe the sound instead of naming the artist;
imply rather than state. The filter runs on the text you submit, so a rejected
call costs nothing but time.

## Working with write_lyrics

`write_lyrics` costs no render. Use it to explore before committing:

1. `write_lyrics` with the brief plus constraints — voice, tense, imagery to
   avoid, what the title line should be.
2. Edit what comes back. Suno's own lyrics skew generic; the value is in the
   structure and the scaffolding, not the poetry.
3. Paste the edited version into `generate_song` as `lyrics`.

Ask for what you actually need in the prompt: "second person, present tense,
no weather metaphors, title line 'Keep the Lights On' as the last line of each
chorus" produces something usable far more often than "a sad breakup song".
