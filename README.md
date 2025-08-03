# Install

```
scp tvbox.py pi@tvbox.local:~/bin/
ssh pi@tvbox.local '~/bin/tvbox.py --install'
```

If `~/bin` doesn't exist:

```
ssh pi@tvbox.local 'mkdir -p ~/bin' # ensure ~/bin exists
```
