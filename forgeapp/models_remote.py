# forgeapp/models_remote.py
# 目的：映射到 battle 项目的三张表（unmanaged, 直写对方 SQLite）
from django.db import models

# —— 与 battle 一致的枚举（可选，方便管理，但不会用于迁移）——
SUBJECT_CHOICES = [
    ("rw", "Reading & Writing"),
    ("math", "Math"),
]
DOMAIN_CHOICES = [
    # R&W
    ("craft_structure", "Craft & Structure"),
    ("info_ideas", "Information & Ideas"),
    ("conventions", "Standard English Conventions"),
    ("expression", "Expression of Ideas"),
    # Math
    ("algebra", "Algebra"),
    ("advanced_math", "Advanced Math"),
    ("psda", "Problem-Solving & Data Analysis"),
    ("geometry_trig", "Geometry & Trigonometry"),
]
QFORMAT_CHOICES = [("mcq", "Multiple Choice"), ("spr", "Student-Produced Response")]

class RemoteAsset(models.Model):
    id = models.BigAutoField(primary_key=True)
    kind = models.CharField(max_length=16, default="image")
    file = models.FileField(upload_to="sat_assets/%Y/%m/%d/")
    alt_text = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "battle_asset"

    def __str__(self):
        return f"{self.kind}: {self.file.name if self.file else ''}"

class RemoteQuestion(models.Model):
    id = models.BigAutoField(primary_key=True)

    subject = models.CharField(max_length=8, choices=SUBJECT_CHOICES, default="rw")
    domain = models.CharField(max_length=32, choices=DOMAIN_CHOICES, blank=True, null=True)
    q_format = models.CharField(max_length=8, choices=QFORMAT_CHOICES, default="mcq")

    set_id = models.CharField(max_length=64, blank=True, null=True)
    source_title = models.CharField(max_length=255, blank=True, default="")
    external_id = models.CharField(max_length=64, blank=True, null=True)

    question = models.TextField()
    passage_text = models.TextField(blank=True, null=True)
    passage_html = models.TextField(blank=True, null=True)

    choice_a = models.CharField(max_length=1000, blank=True, default="")
    choice_b = models.CharField(max_length=1000, blank=True, default="")
    choice_c = models.CharField(max_length=1000, blank=True, default="")
    choice_d = models.CharField(max_length=1000, blank=True, default="")
    answer = models.CharField(max_length=1, blank=True, null=True)

    answer_spr = models.JSONField(blank=True, null=True)

    difficulty = models.IntegerField(default=3)
    question_type = models.CharField(max_length=1000, blank=True, null=True)
    tags = models.JSONField(blank=True, null=True)

    explanation = models.TextField(blank=True, null=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = "battle_question"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.subject}/{self.domain or self.question_type or '-'}] Q{self.pk}"

class RemoteQuestionAssets(models.Model):
    id = models.BigAutoField(primary_key=True)
    question = models.ForeignKey(RemoteQuestion, on_delete=models.DO_NOTHING, db_column="question_id")
    asset = models.ForeignKey(RemoteAsset, on_delete=models.DO_NOTHING, db_column="asset_id")

    class Meta:
        managed = False
        db_table = "battle_question_assets"
