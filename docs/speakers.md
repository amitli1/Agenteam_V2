# General Information:
```
List playback devices:
    aplay -l
List recording devices:
    arecord -l
    
plughw:CARD,DEVICE
```
# Play:
```
aplay -D plughw:1,0 test.wav
```

# Record:
```
arecord -D plughw:2,0 \
    -f S16_LE \
    -r 16000 \
    -c 1 \
    -d 5 \
    test_mic.wav
```