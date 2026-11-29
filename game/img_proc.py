""" image processing and visual analysis for Majsoul game screen"""
from enum import Enum, auto
import io
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image, ImageChops, ImageStat
import common.utils as utils
from common.utils import Folder
from common.log_helper import LOGGER
from .browser import GameBrowser


def img_avg_diff(base_img:Image.Image, input_img:Image.Image, mask_img:Image.Image = None) -> float:
    """ Calculate the average difference between two images.
    given an optional mask file (black indicates ignored pixels).
    input image will be resized to mask size, or size of base_img if mask N/A
    Params:
        base_img (Image): base image PIL format .
        input_img (Image): image to compare to base, PIL format 
        mask_img (Image): mask image (optional), only non-black area are compared.
    Return:
        float: average pixel difference (only unmasked area)
    """
    # input_img = Image.open(input_file).convert('RGB')
    # resize input to mask or base img
    if mask_img:
        img_size = mask_img.size
        base_img = base_img.resize(img_size, Image.Resampling.LANCZOS)
    else:
        img_size = base_img.size
    input_img = input_img.resize(img_size, Image.Resampling.LANCZOS)
    
    if mask_img:    # apply mask if there is
        # Set all non-black pixels to white
        modified_mask = mask_img.point(lambda p: 255 if p != 0 else 0)
    
        # Apply the modified mask
        base_img.putalpha(modified_mask)
        input_img.putalpha(modified_mask)
        base_img = Image.composite(base_img, Image.new('RGB', base_img.size, 'white'), modified_mask)
        input_img = Image.composite(input_img, Image.new('RGB', input_img.size, 'white'), modified_mask)
    
    # Compare the images (after applying the mask)
    diff = ImageChops.difference(base_img, input_img)
    stat = ImageStat.Stat(diff, mask=modified_mask)  # Use modified mask to ignore black pixels
    
    # Calculate the average difference only for non-ignored pixels
    non_ignored_pixels = sum(modified_mask.point(lambda p: p > 0 and 255).convert("L").point(bool).getdata())
    # Correct calculation of average difference
    if non_ignored_pixels:
        avg_diff = sum(stat.mean) / len(stat.mean)
    else:
        avg_diff = 0    
    return avg_diff


class ImgTemp(Enum):
    """ game image templates"""
    MAIN_MENU = auto()
    ACTIVITY_BACK = auto()
    

class GameVisual:
    """ image analysis for game screen"""
    
    def __init__(self, browser:GameBrowser) -> None:
        self.browser = browser
        if not browser:
            raise ValueError("Browser is None")
        
        self.temp_dict = {}
        """ image template dict {ImgTemp: (image_file, mask_file), ...}"""
        self._load_imgs()
        
    def _load_imgs(self) -> None:
        """ load all template images"""
        files = [
            (ImgTemp.MAIN_MENU, 'mainmenu.png', 'mainmenu_mask.png'),
            (ImgTemp.ACTIVITY_BACK, 'btn_activity_back.png', None)
        ]
        for loc, img_file, mask_file in files:
            img_file = utils.sub_file(Folder.RES, img_file)
            img_mainmenu = Image.open(img_file).convert('RGB')
            mask_mainmenu = None
            if mask_file:       # mask is optional
                mask_mainmenu = Image.open(utils.sub_file(Folder.RES, mask_file)).convert('L')
            self.temp_dict[loc] = (img_mainmenu, mask_mainmenu)


    def comp_temp(self, tmp:ImgTemp, thres:float=30) -> tuple[bool, float]:
        """ compare current screen to template
        params:
            tmp (ImgTemp): template img to compare to
            thres (float): threshold, diff lower than which is considered a match
        return:
            bool: True if the current screen matches the template
            float: average difference between current screen and loc template"""
        img_bytes = self.browser.screen_shot()
        if img_bytes is None:
            return False, -1
        img_io = io.BytesIO(img_bytes)
        img_input = Image.open(img_io).convert('RGB')
        # if not img_file:
        #     return False, -1
        base_img, mask = self.temp_dict[tmp]
        try:
            diff = img_avg_diff(base_img, img_input, mask)
            return diff < thres, diff
        except Exception as e:
            LOGGER.error("Error in testing template %s: %s", tmp.name, e, exc_info=True)
            return False, -1

    def locate_temp(self, tmp:ImgTemp, thres:float=30) -> tuple[int, int] | None:
        """ locate the template position on the current screen (coarse+fine match)
        params:
            tmp (ImgTemp): template to locate
            thres (float): avg diff threshold for the fine match
        returns:
            (x, y): center of the matched region in screenshot coords, or None"""
        img_bytes = self.browser.screen_shot()
        if img_bytes is None:
            return None
        try:
            img_input = Image.open(io.BytesIO(img_bytes)).convert('RGB')
            base_img, _mask = self.temp_dict[tmp]
            DS = 4
            w_s = np.asarray(img_input.resize((img_input.width // DS, img_input.height // DS),
                                              Image.Resampling.LANCZOS), dtype=np.float32)
            t_s = np.asarray(base_img.resize((max(1, base_img.width // DS), max(1, base_img.height // DS)),
                                             Image.Resampling.LANCZOS), dtype=np.float32)
            if t_s.shape[0] > w_s.shape[0] or t_s.shape[1] > w_s.shape[1]:
                return None
            views = sliding_window_view(w_s, (t_s.shape[0], t_s.shape[1], t_s.shape[2]))
            diffs = np.abs(views - t_s).mean(axis=(-3, -2, -1))
            arg = int(diffs.argmin())
            iy, ix, *_ = np.unravel_index(arg, diffs.shape)
            if diffs.flat[arg] > thres * 3:     # coarse gate: nothing like the template on screen
                return None
            pad = 12 * DS
            x0 = max(0, ix * DS - pad)
            y0 = max(0, iy * DS - pad)
            t_full = np.asarray(base_img, dtype=np.float32)
            region = np.asarray(img_input, dtype=np.float32)[y0:y0 + t_full.shape[0] + pad * 2,
                                                             x0:x0 + t_full.shape[1] + pad * 2]
            if region.shape[0] < t_full.shape[0] or region.shape[1] < t_full.shape[1]:
                return None
            views_f = sliding_window_view(region, (t_full.shape[0], t_full.shape[1], t_full.shape[2]))
            diffs_f = np.abs(views_f - t_full).mean(axis=(-3, -2, -1))
            arg_f = int(diffs_f.argmin())
            fy, fx, *_ = np.unravel_index(arg_f, diffs_f.shape)
            fscore = float(diffs_f.flat[arg_f])
            if fscore > thres:
                return None
            cx = x0 + fx + t_full.shape[1] // 2
            cy = y0 + fy + t_full.shape[0] // 2
            LOGGER.debug("Located template %s at (%d,%d), diff %.1f", tmp.name, cx, cy, fscore)
            return (int(cx), int(cy))
        except Exception as e:
            LOGGER.error("Error locating template %s: %s", tmp.name, e, exc_info=True)
            return None