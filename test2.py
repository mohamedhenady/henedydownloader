from core.downloader import Downloader
import logging
logging.basicConfig(level=logging.DEBUG)
print('start')
d=Downloader()
d._run('https://www.youtube.com/watch?v=jNQXAC9IVRw', '.', 'bestaudio/best', False, 'mp4', None, False, lambda x:print('prog',x), lambda x:print('done',x), lambda x:print('err',x), {})
print('end')