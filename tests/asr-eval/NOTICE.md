# Attribution and licence for the ArzEn evaluation set

**Standing release invariant: nothing from this set is ever published or shipped. The
audio and the reference transcripts are held privately outside this repository and are
not published here, and nothing from this set goes into an installer or a public
release. The audio is for internal measurement only.**

The 30 audio clips and the 30 reference transcripts are derived from the ArzEn speech
corpus. They live in a private copy outside this repository; only the procedure and
this attribution are here.

## Citation

Hamed, Injy, Ngoc Thang Vu, and Slim Abdennadher. "ArzEn: A Speech Corpus for
Code-switched Egyptian Arabic-English." In Proceedings of the 12th Language Resources
and Evaluation Conference (LREC 2020), pages 4237-4246, Marseille.

- Corpus page: https://sites.google.com/view/arzen-corpus/home
- Paper: https://aclanthology.org/2020.lrec-1.523/

## Where these files came from

- Source copy: https://huggingface.co/datasets/marioraafat10/arzen-clean
- Revision: `b0ae14b4b8fbd209bbadf2cb94dd56fe0b648d45`
- Split used: `test` (13 participants, none of them in the ArzEn train split)
- Only the participant utterances were available in that copy; the interviewer's turns
  are not in it.

What the set adds to the source: consecutive utterances from one interview are
concatenated with 0.30 s of silence into 30 clips of 10 to 40 seconds, the audio is
re-encoded losslessly to 16 kHz mono FLAC, and the reference files give the segment
boundaries in the assembled timeline. Nothing else was changed. `manifest.json`, kept
with the private copy, records the source utterance ids for every clip.

## Licence status, and what to do about it

The repackaged copy on Hugging Face states CC BY-SA 4.0 and ships the licence text as
`LICENSE-CC-BY-SA-4.0.txt` here, so that is the licence this folder carries. Two things
are worth knowing before this folder goes anywhere:

1. The original corpus page does not state a licence in so many words. It says the
   corpus is publicly available to support research, and the LREC paper that describes
   it is published under CC-BY-NC.
2. The derivative copy is a third party's repackaging, so its CC BY-SA 4.0 statement is
   that party's reading of the upstream terms, not the corpus authors' own words.

What that means in practice:

- Using the set to measure our own build, and keeping it in a private copy outside this
  repository, is within what the corpus is published for, and CC BY-SA 4.0 permits it as
  long as the attribution above and the licence travel with the files. That is what this
  file does.
- The set is never published. It must not go into the installer, a public release, or a
  public repository, and that is a decision already taken, not a question to revisit per
  release. ShareAlike would reach anything we published built on it, and the upstream
  terms are not clear enough to lean on for a product.
- If a shipped or public reference set is needed, record one in-house in the format
  described in `README.md`. Twenty clips of 30 seconds, recorded and transcribed by us,
  removes the question entirely and covers noise and overlap that this set does not.

The scoring script (`tools/measure.py`) and the procedure are ours and carry no
obligation from the corpus licence.
