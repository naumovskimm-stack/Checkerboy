# A stereo track in an AAF (27 Dec 2026)

Test 16 is built like this and opens in Pro Tools (User, 27 Dec 2026). On which track the music lands is not confirmed yet.
`aaf_writer.py` does it for the app. Avid's own import code (`aaf_pt_check.py`) reads it as one stereo track.

- Track: the timeline slot gets `TimelineMobAttributeList` = [TaggedValue `_TRACK_FORMAT`, whole number 2]. Mono tracks get nothing.
- Clip: OperationGroup "Audio Channel Combiner" (`6b46dd7a-132d-4856-ab21-8b751d8462ec`, sound, 1 input in the definition, IsTimeWarp False, category Effect).
  InputSegments = [left clip, right clip], same length. Left first is a guess, test with two different beeps.
- The sounds stay mono, one per side. A gain group goes around the combiner.
- Build both sides the same way: one side made by `add_sound`, the other copied from Premiere gave an assertion in AAF_Import.cpp.
- Without the `_TRACK_FORMAT` mark the import code calls the track mono and complains about every clip.

```python
# file opened with extensions=False, so the property has to be added first
f.metadict.classdefs_by_name['TimelineMobSlot'].register_propertydef(
    'TimelineMobAttributeList', '107f8331-1914-4234-b2c4-5a3eb755b7ca', None, '05060800-0000-0000-060e-2b3401040101', True)
op = f.create.OperationDef('6b46dd7a-132d-4856-ab21-8b751d8462ec', 'Audio Channel Combiner', 'Audio Channel Combiner')
f.dictionary.register_def(op)
op.media_kind, op.number_inputs = 'sound', 1
op['IsTimeWarp'].value, op['OperationCategory'].value = False, 'OperationCategory_Effect'
slot['TimelineMobAttributeList'].value = [f.create.TaggedValue('_TRACK_FORMAT', 2)]
pair = f.create.OperationGroup(op, length, 'sound')
pair['InputSegments'].value = [left, right]     # two SourceClips
```
