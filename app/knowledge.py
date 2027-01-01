"""Per-file lexical retrieval using Chinese bigrams and BM25 length normalization."""
import math
import re
from collections import Counter


# Keep subject-specific single characters without treating every Chinese
# character in a long question as a search term.
SHORT_TERMS = frozenset("圆角弧弦球轴线点面体力功热光声电磁波氧氢碳酸碱盐根幂")
NON_MATH = re.compile("圆明园|圆桌会议|圆满|团圆|元宵圆子|汤圆|花好月圆|圆梦|圆滑|圆通|方圆|圆润|圆舞曲")


def subject_text(text):
    return NON_MATH.sub(" ", text)


def tag_matches(tag, text):
    term = tag.strip().casefold()
    if len(term) >= 2:
        return term in text.casefold()
    return term in SHORT_TERMS and term in subject_text(text)


def tokens(text):
    parts=re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+",text.casefold())
    return [s for word in parts for s in
            ([word] if word.isascii() or len(word)==1 else
             [word[i:i+2] for i in range(len(word)-1)])]


def retrieve(text,query):
    if not isinstance(text,str) or not 1<=len(text.strip())<=200000:
        raise ValueError("请提供 20 万字以内的讲义")
    if not isinstance(query,str) or not 1<=len(query.strip())<=200:
        raise ValueError("请先填写知识点")
    q=set(tokens(query))
    singles={t for t in q if len(t)==1 and "\u4e00" <= t <= "\u9fff"}
    chunks=[]
    for n,line in enumerate(text.splitlines(),1):
        for pos in range(0,len(line),460):
            block=line[pos:pos+500].strip()
            if block:
                terms=Counter(tokens(block))
                if singles:
                    clean=subject_text(block)
                    for term in singles:
                        terms[term]=clean.count(term)
                        if not terms[term]:
                            del terms[term]
                chunks.append((n,pos,block,terms))
                if len(chunks)>4000:
                    raise ValueError("讲义段落过多，请按章节导入")
    df=Counter(t for _,_,_,terms in chunks for t in terms.keys() & q)
    avg=max(1,sum(sum(terms.values()) for *_,terms in chunks)/len(chunks))
    ranked=[]
    for line,start,block,counts in chunks:
        k=1.2*(.25+.75*sum(counts.values())/avg)
        score=sum(math.log(1+(len(chunks)-df[t]+.5)/(df[t]+.5))*counts[t]*2.2/(counts[t]+k)
                  for t in q if counts[t])
        if score:
            ranked.append(dict(line=line,offset=start,text=block,score=round(score,4)))
    return sorted(ranked,key=lambda item:-item["score"])[:3]
