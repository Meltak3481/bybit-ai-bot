import numpy as np
import pandas as pd

def sma(series, period):
    return series.rolling(window=period).mean()

def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()

def atr(high, low, close, period=14):
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low  - close.shift(1)).abs()
    ], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()

def rsi(close, period=14):
    delta    = close.diff()
    gain     = delta.where(delta > 0, 0.0)
    loss     = -delta.where(delta < 0, 0.0)
    avg_gain = gain.ewm(alpha=1/period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

def macd_histogram(close, fast=12, slow=26, signal=9):
    ema_fast    = close.ewm(span=fast,   adjust=False).mean()
    ema_slow    = close.ewm(span=slow,   adjust=False).mean()
    macd_line   = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line - signal_line

def macd_sinyal(close, fast=12, slow=26, signal=9):
    """
    Kapanmis mumlar uzerinden MACD analizi.
    Her coin kendi MACD parametresini verebilir.
    
    iloc[-2] = son kapanmis mum
    iloc[-3] = ondan onceki mum
    iloc[-4] = iki once

    Donus:       onceki negatif, simdi pozitif (tam kesisim)
    Hazirlandi:  iki once negatif > bir once negatif (kirmizi zayifliyor)
                 yani dip yapmis, yukari donuyor ama henuz sifiri gecmemis
    
    Long icin:   donus VEYA hazirlandi → iki once < bir once < 0
    Short icin:  donus VEYA hazirlandi → iki once > bir once > 0
    """
    hist = macd_histogram(close, fast, slow, signal)

    h_simdi  = float(hist.iloc[-2])  # son kapanmis mum
    h_onceki = float(hist.iloc[-3])  # bir onceki kapanmis mum
    h_evvel  = float(hist.iloc[-4])  # iki onceki kapanmis mum

    # Tam donus: kirmizidan yesile
    long_donus  = h_onceki < 0 and h_simdi > 0
    short_donus = h_onceki > 0 and h_simdi < 0

    # Hazirlandi: hala kirmizi ama zayifliyor (dip yapti, yukari donuyor)
    long_hazir  = h_evvel < h_onceki < 0   # kirmizi ama yukseliyor
    short_hazir = h_evvel > h_onceki > 0   # yesil ama dusuyur

    long_giris  = long_donus  or long_hazir
    short_giris = short_donus or short_hazir

    durum = ""
    if long_donus:   durum = "LONG DONUS"
    elif long_hazir: durum = "LONG HAZIR"
    elif short_donus:  durum = "SHORT DONUS"
    elif short_hazir:  durum = "SHORT HAZIR"
    else:              durum = f"bekle({h_simdi:.5f})"

    return long_giris, short_giris, h_simdi, h_onceki, h_evvel, durum

def bollinger(close, period=20, std_dev=2.0):
    """
    Bollinger Bantlari + yardimci degerler.
    Kapanmis mum icin iloc[-2] kullan.
    """
    mid   = close.rolling(period).mean()
    std   = close.rolling(period).std()
    upper = mid + std * std_dev
    lower = mid - std * std_dev
    pctb  = (close - lower) / (upper - lower).replace(0, np.nan)
    bw    = (upper - lower) / mid
    return upper, mid, lower, pctb, bw

def bb_bolge(close, period=20, std_dev=2.0, esik=0.25):
    """
    Son kapanmis mumda (iloc[-2]) BB bolgesi.
    alt_bolge: pctb <= esik  (long bolgesi)
    ust_bolge: pctb >= 1-esik (short bolgesi)
    esik=0.25 → alt %25 ve ust %25
    """
    upper, mid, lower, pctb, bw = bollinger(close, period, std_dev)
    p = float(pctb.iloc[-2])  # kapanmis mum
    if pd.isna(p):
        return False, False, 0.5
    return p <= esik, p >= (1.0 - esik), round(p, 3)

def volume_spike(volume, period=10, multiplier=1.5):
    """Son kapanmis mumun hacmi ortalamadan yuksek mi?"""
    avg = volume.rolling(period).mean()
    # iloc[-2] = son kapanmis mum hacmi
    return bool(volume.iloc[-2] > float(avg.iloc[-2]) * multiplier)

def adx_hesapla(high, low, close, period=14):
    plus_dm  = high.diff()
    minus_dm = -low.diff()
    plus_dm  = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0.0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0.0)
    tr = pd.concat([high - low,
                    (high - close.shift(1)).abs(),
                    (low  - close.shift(1)).abs()], axis=1).max(axis=1)
    atr_val  = tr.ewm(alpha=1/period, min_periods=period).mean()
    plus_di  = 100 * (plus_dm.ewm(alpha=1/period, min_periods=period).mean() / atr_val)
    minus_di = 100 * (minus_dm.ewm(alpha=1/period, min_periods=period).mean() / atr_val)
    dx = 100 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan))
    return dx.ewm(alpha=1/period, min_periods=period).mean()

def chop_index(high, low, close, period=14):
    tr = pd.concat([high - low,
                    (high - close.shift(1)).abs(),
                    (low  - close.shift(1)).abs()], axis=1).max(axis=1)
    atr_sum  = tr.rolling(period).sum()
    hl_range = high.rolling(period).max() - low.rolling(period).min()
    return 100 * np.log10(atr_sum / hl_range.replace(0, np.nan)) / np.log10(period)

def cmf(high, low, close, volume, period=20):
    mfm = ((close - low) - (high - close)) / (high - low).replace(0, np.nan)
    mfv = mfm * volume
    return mfv.rolling(period).sum() / volume.rolling(period).sum().replace(0, np.nan)

def kdj_indicator(high, low, close, period=9, signal=3):
    lowest  = low.rolling(period).min()
    highest = high.rolling(period).max()
    rsv = 100 * (close - lowest) / (highest - lowest).replace(0, np.nan)
    k   = rsv.ewm(com=signal-1, adjust=False).mean()
    d   = k.ewm(com=signal-1, adjust=False).mean()
    j   = 3 * k - 2 * d
    return j

def williams_r(high, low, close, period=14):
    highest = high.rolling(period).max()
    lowest  = low.rolling(period).min()
    return -100 * (highest - close) / (highest - lowest).replace(0, np.nan)
