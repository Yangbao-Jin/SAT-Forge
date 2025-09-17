# forgeapp/models.py
from django.db import models
from django.utils import timezone


class Question(models.Model):
    """
    生成器本地题库：一题一行；图片/表格等资产放在 Asset 里通过外键关联。
    """
    qid = models.CharField("Question ID", max_length=64, unique=True)  # 对应生成 JSON 的 id
    subject = models.CharField(
        max_length=16,
        choices=(("rw", "Reading & Writing"), ("math", "Math")),
    )
    domain = models.CharField(max_length=64)       # craft_structure / algebra / ...
    q_format = models.CharField(
        "Format",
        max_length=8,
        choices=(("mcq", "MCQ"), ("spr", "SPR")),
    )

    question = models.TextField("Stem")
    passage_text = models.TextField(blank=True, null=True)

    choices = models.JSONField(default=list, blank=True)      # MCQ 选项数组
    answer = models.CharField(max_length=1, blank=True, null=True)  # A/B/C/D
    answer_spr = models.JSONField(blank=True, null=True)      # 自填题答案结构

    difficulty = models.IntegerField(default=2)
    explanation = models.TextField(blank=True, null=True)

    set_id = models.CharField(max_length=128, blank=True, null=True)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["subject", "domain", "q_format"]),
            models.Index(fields=["set_id"]),
        ]

    def __str__(self):
        return f"[{self.qid}] {self.subject}/{self.domain} {self.q_format}"


class Asset(models.Model):
    """
    题目资产（图片/表格等），与题一对多。
    """
    question = models.ForeignKey(Question, related_name="assets", on_delete=models.CASCADE)
    kind = models.CharField(
        max_length=16,
        choices=(("image", "image"), ("table", "table")),
    )
    role = models.CharField(max_length=64, blank=True, null=True)   # e.g. diagram, data-table
    position = models.IntegerField(default=0)                       # 资产相对顺序
    prompt = models.TextField(blank=True, null=True)                # 生成图的提示词
    description = models.TextField(blank=True, null=True)
    file_path = models.CharField(max_length=512, blank=True, null=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.kind}#{self.position} for {self.question.qid}"
